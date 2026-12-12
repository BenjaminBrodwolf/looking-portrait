#!/usr/bin/env python3
"""Make the sprites of an export much smaller for the player's sharp mode (sharp="1").

    python tools/sprite_slim.py <folder with manifest.json>            # finds the smallest quality with no loss against plain quality 72
    python tools/sprite_slim.py <folder with manifest.json> --quality 88

In sharp mode the player shows the MIDDLE frame, moved to the pose. From the other frames it reads only
the area round the eyes. So in every other frame the rest is made soft here (blurred): soft pictures
cost WebP almost nothing. With WebGL the result on screen is the same; the files are 3-5x smaller.
Without WebGL (rare) the player shows the frames directly: then the face is soft outside the eyes when
the head is turned. Do not use this for portraits that run without sharp="1".

Give it a high-quality export (generate.py --quality 100), so the pictures are compressed only once.
Works on <name>.webp, <name>-smile.webp and the faces <name>-x-<face>.webp, with the eye outlines ("lids") from manifest.json.
"""
import argparse
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

try:
    import webp  # pip install webp
except ImportError:
    raise SystemExit("this tool needs: pip install webp")

Image.MAX_IMAGE_PIXELS = None


def eye_keep(lids, size):
    """1 round both eyes of one frame (with a wide safety edge), 0 elsewhere, soft border."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    keep = np.zeros((size, size), np.float32)
    for e in range(2):
        v = lids[e * 20:e * 20 + 20]
        x0, x1 = v[0], v[1]
        ew = x1 - x0
        if ew < 1:
            continue
        yc = 0.5 * (v[6] + v[15])
        # the player's eye area reaches 0.4 eye widths to the sides and 0.7 up/down, measured in the
        # middle frame; here 1.0 / 1.3 stay untouched and the border fades until 1.4 / 1.7
        d = np.maximum(np.maximum(x0 - xx, xx - x1) / ew - 1.0, np.abs(yy - yc) / ew - 1.3)
        keep = np.maximum(keep, 1 - np.clip(d / 0.4, 0, 1))
    return keep


def soften(im, lids, n, blur):
    """All frames but the middle one: soft outside the eyes."""
    im = im.copy()
    size = im.width // n
    for ci in range(n * n):
        if ci == n * n // 2:
            continue
        box = ((ci % n) * size, (ci // n) * size, (ci % n + 1) * size, (ci // n + 1) * size)
        cell = im.crop(box)
        soft = cell.filter(ImageFilter.GaussianBlur(blur * size / 600))
        k = eye_keep(lids[ci * 40:ci * 40 + 40], size)[..., None]
        out = np.asarray(cell, np.float32) * k + np.asarray(soft, np.float32) * (1 - k)
        im.paste(Image.fromarray(out.round().astype(np.uint8)), box)
    return im


def encode(im, quality):
    # No loop filter: with so much soft area libwebp picks a strong one (60), and that takes the fine
    # cracks and brush strokes out of the middle frame. Pillow cannot set it, the "webp" package can.
    cfg = webp.WebPConfig.new(quality=quality)
    cfg.ptr.method, cfg.ptr.filter_strength = 6, 0
    return bytes(webp.WebPPicture.from_pil(im).encode(cfg).buffer())


def mid_scores(data_or_im, ref_mid, n):
    """How good is the middle frame: PSNR against the source, and how much fine detail it has."""
    im = data_or_im if isinstance(data_or_im, Image.Image) else Image.open(io.BytesIO(data_or_im)).convert("RGB")
    size = im.width // n
    c = n // 2
    a = np.asarray(im.crop((c * size, c * size, (c + 1) * size, (c + 1) * size)), np.float32)
    g = a.mean(2)
    detail = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]).mean()
    psnr = 99.0 if ref_mid is None else 10 * np.log10(255 ** 2 / max(1e-6, ((a - ref_mid) ** 2).mean()))
    return psnr, detail, a


def slim(path: Path, lids, n: int, quality, blur: float, match: int):
    """quality = a number, or None: the smallest quality whose middle frame is at least as good as a
    plain WebP of the whole sprite at quality `match` (closer to the source AND as much fine detail)."""
    src = Image.open(path).convert("RGB")
    before = path.stat().st_size
    soft = soften(src, lids, n, blur)
    if quality is None:
        _, _, ref_mid = mid_scores(src, None, n)
        buf = io.BytesIO()
        src.save(buf, "WEBP", quality=match, method=4)
        plain = buf.getvalue()
        p0, d0, _ = mid_scores(plain, ref_mid, n)
        lo, hi, best = 50, 96, None
        while lo <= hi:
            q = (lo + hi) // 2
            data = encode(soft, q)
            p, d, _ = mid_scores(data, ref_mid, n)
            if p >= p0 + 0.5 and d >= d0:
                best, hi = (q, data), q - 1
            else:
                lo = q + 1
        if best is None:
            best = (96, encode(soft, 96))
        quality, data = best
        print(f"  plain quality {match}: {len(plain) / 1e6:.2f} MB -> slim quality {quality}")
    else:
        data = encode(soft, quality)
    path.write_bytes(data)
    return before, len(data), quality


def calm_flow(path: Path, n: int, sigma: float):
    """
    Make the motion map (flow sprite) smoother. On paintings the measured motion follows cracks and brush
    strokes that the model smeared in far-turned frames. The middle frame, moved by that map, then shows
    fine waves (like wood grain) and streaks at the head edge. A soft blur per frame removes them.
    sigma = blur radius in flow pixels at 600 px frames (the flow is 1/4 size, so 4 = 16 frame pixels).
    """
    import cv2
    a = np.array(Image.open(path).convert("RGB"))
    h, w = a.shape[0] // n, a.shape[1] // n
    sig = sigma * w / 150
    for r in range(n):
        for c in range(n):
            cell = a[r * h:(r + 1) * h, c * w:(c + 1) * w, :2].astype(np.float32)
            cell = cv2.GaussianBlur(cell, (0, 0), sig, borderType=cv2.BORDER_REPLICATE)
            a[r * h:(r + 1) * h, c * w:(c + 1) * w, :2] = np.clip(np.round(cell), 1, 255).astype(np.uint8)
    Image.fromarray(a).save(path, "WEBP", lossless=True, quality=100, method=6)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--quality", type=int, default=None, help="WebP quality of the result (default: found by --match)")
    ap.add_argument("--match", type=int, default=72, help="be at least as good as a plain WebP at this quality")
    ap.add_argument("--blur", type=float, default=5.0, help="blur radius in pixels at 600 px frames")
    ap.add_argument("--flow-smooth", type=float, default=0, help="also make the motion map smoother (0 = leave it; 4 is good for paintings with a strong turn)")
    a = ap.parse_args()
    mp = a.folder / "manifest.json"
    m = json.loads(mp.read_text())
    n = int(m["grid"])
    ex = m.get("extras", {})
    if n % 2 == 0 or "lids" not in ex or "flow" not in ex:
        raise SystemExit("needs an odd grid, lids and flow (the sharp mode needs them too)")
    lids = [float(v) for v in ex["lids"].split()]
    b, s, q = slim(a.folder / m["sprite"], lids, n, a.quality, a.blur, a.match)
    m["bytes"] = s
    print(f"{m['sprite']}: {b / 1e6:.2f} -> {s / 1e6:.2f} MB")
    if ex.get("smile"):
        b, s, _ = slim(a.folder / ex["smile"], lids, n, q, a.blur, a.match)  # same quality as the main sprite
        print(f"{ex['smile']}: {b / 1e6:.2f} -> {s / 1e6:.2f} MB")
    for key, f in (m.get("mimik") or {}).items():  # more faces: sprites like the smile's
        if f.get("img") and (a.folder / f["img"]).exists():
            b, s, _ = slim(a.folder / f["img"], lids, n, q, a.blur, a.match)
            f["bytes"] = s + (a.folder / f["flow"]).stat().st_size
            print(f"{f['img']}: {b / 1e6:.2f} -> {s / 1e6:.2f} MB")
    if a.flow_smooth > 0 and not m.get("flow_smooth"):
        calm_flow(a.folder / ex["flow"], n, a.flow_smooth)
        m["flow_smooth"] = a.flow_smooth
        print(f"{ex['flow']}: smoother (radius {a.flow_smooth:g})")
    m["slim"] = True
    if "extra_bytes" in m:
        m["extra_bytes"] = sum((a.folder / ex[k]).stat().st_size for k in ("flow", "smile", "smile-flow", "blink") if ex.get(k) and (a.folder / ex[k]).exists())
    mp.write_text(json.dumps(m, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
