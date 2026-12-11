#!/usr/bin/env python3
"""
Test export without the AI: every frame is the photo with a colored code block in the
middle of the head area. Red = row, green = column, blue = kind (200 open, 0 blink,
100 smile). The browser test reads this color back to check which frame the script shows.

  python tools/fake_export.py photo.jpg --full --out dist-test
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generate import eye_point, fit, square_crop  # noqa: E402
from lookingportrait.export import export, write_pages  # noqa: E402
from lookingportrait.face import landmarks  # noqa: E402


def code_color(r, c, blue=200):
    return (40 + r * 25, 40 + c * 25, blue)  # RGB


def fake_body(work, out: Path, patch) -> dict:
    """
    A body model without the AI (see lookingportrait/body.py): a flat relief of the whole picture, everything is
    "person". So the browser test sees the raster's color code on the relief. With --body.
    """
    import json
    from PIL import Image
    H, W = work.shape[:2]
    f = min(1.0, 1200 / max(H, W))
    im = Image.fromarray(work).resize((round(W * f), round(H * f)), Image.LANCZOS)
    w, h = im.size
    im.convert("RGBA").save(out / "body-person.webp", lossless=True, exact=True)
    im.save(out / "body-bg.webp", quality=80)
    maps = np.zeros((64, 64 * w // h, 3), np.uint8)
    maps[..., 0], maps[..., 1], maps[..., 2] = 128, 255, 255          # depth flat, all turns, all person
    Image.fromarray(maps).save(out / "body-maps.png")
    x, y, pw, ph = patch
    cx, cy = x + pw / 2, y + ph / 2
    meta = {"kind": "body", "version": 3, "width": w, "height": h, "person": "body-person.webp", "background": "body-bg.webp",
            "maps": "body-maps.png", "depth_range": 0.2, "nose_depth": 0.5,
            "face": {"x": cx, "y": cy, "width": pw / 2, "chin": y + ph * 0.8, "top": y + ph * 0.2},
            "pivot": {"x": cx, "y": y + ph * 0.7, "back": 0.2}, "nose": {"x": cx, "y": cy}}
    (out / "body.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    files = ["body.json", "body-person.webp", "body-bg.webp", "body-maps.png"]
    return {"version": 1, "meta": "body.json", "patch": list(patch), "gaze": False, "files": files,
            "bytes": sum((out / f).stat().st_size for f in files)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("photo", type=Path)
    p.add_argument("--full", action="store_true")
    p.add_argument("--grid", type=int, default=7)
    p.add_argument("--name", default="fake")
    p.add_argument("--out", type=Path, default=Path("dist-test"))
    p.add_argument("--mimik", action="store_true",
                   help="with two more faces (brauen: blue 50, zwinkern: blue 150) and a tiny trigger video, for tools/test_mimik.js")
    p.add_argument("--body", action="store_true", help="with a fake body model (body mode), for tools/test_body.js")
    a = p.parse_args()

    img = cv2.cvtColor(cv2.imread(str(a.photo)), cv2.COLOR_BGR2RGB)
    lmk = landmarks(img)
    work = fit(img, 2400) if a.full else square_crop(img, lmk, 2.6, -0.12, 1024)
    lmk = landmarks(work)
    H, W = work.shape[:2]
    if a.full:  # rough head box, like the paste-back mask of the real renderer
        x0, y0 = lmk.min(0)
        x1, y1 = lmk.max(0)
        f = max(x1 - x0, y1 - y0)
        bx, by = int(max(0, x0 - 0.6 * f)), int(max(0, y0 - 0.8 * f))
        bw, bh = int(min(W, x1 + 0.6 * f) - bx), int(min(H, y1 + 0.6 * f) - by)
    else:
        bx, by, bw, bh = 0, 0, W, H
    ex, ey = eye_point(lmk, work.shape)

    frames = Path("work") / (a.name + "-fake")
    frames.mkdir(parents=True, exist_ok=True)
    for f in [*frames.glob("*.png"), *frames.glob("*.npy")]:
        f.unlink()
    if a.full:
        cv2.imwrite(str(frames / "poster.png"), cv2.cvtColor(work, cv2.COLOR_RGB2BGR))
    n = a.grid
    for r in range(n):
        for c in range(n):
            cx, cy, s = bw // 2, bh // 2, max(8, min(bw, bh) // 6)
            for prefix, blue in (("", 200), ("blink_", 0), ("smile_", 100),
                                 *((("x-brauen_", 50), ("x-zwinkern_", 150)) if a.mimik else ())):
                fr = work[by:by + bh, bx:bx + bw].copy()
                fr[cy - s:cy + s, cx - s:cx + s] = code_color(r, c, blue)
                cv2.imwrite(str(frames / f"{prefix}{r}_{c}.png"), cv2.cvtColor(fr, cv2.COLOR_RGB2BGR))
            alpha = np.zeros((bh, bw), np.uint8)  # the "eyes": here the code block
            alpha[cy - s:cy + s, cx - s:cx + s] = 255
            np.save(frames / f"blink_alpha_{r}_{c}.npy", alpha)
    layout = {"eye": [ex, ey], "ratio": [W, H],
              "patch": [round(bx / W, 5), round(by / H, 5), round(bw / W, 5), round(bh / H, 5)],
              "patch_px": [bx, by, bw, bh]}
    if a.mimik and not a.full:
        from generate import crop_box
        layout["crop"] = crop_box(img, landmarks(img), 2.6, -0.12)
    m = export(frames, a.out / a.name, a.name, n, 720, 90, "test", layout, {"fake": True}, ["brauen", "zwinkern"] if a.mimik else [])
    if a.mimik:  # a 1 s video of the work picture: what the portrait plays on a trigger
        import shutil
        import subprocess
        v = a.out / a.name / f"{a.name}-video.mp4"
        cv2.imwrite(str(frames / "v.png"), cv2.cvtColor(img if not a.full else work, cv2.COLOR_RGB2BGR))
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(frames / "v.png"), "-vf",
                            "scale=320:-2,format=yuv420p", "-r", "25", "-c:v", "libx264", str(v)], check=True)
            m["video"] = {"file": v.name, "seconds": 1}
        write_pages(a.out / a.name, m)
    if a.body:
        m["body"] = fake_body(work, a.out / a.name, layout["patch"])
        m["player"] = {"body": 1}
        write_pages(a.out / a.name, m)
    print(m)


if __name__ == "__main__":
    main()
