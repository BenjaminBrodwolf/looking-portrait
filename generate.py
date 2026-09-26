#!/usr/bin/env python3
"""
Make a "head follows the mouse" portrait from one photo.

  python generate.py foto.jpg                 # -> dist/foto/
  python generate.py foto.jpg --name anna --grid 9 --alt "Anna Muster"
  python generate.py foto.jpg --preview       # quick 3x3 check first

Frames are cached in work/<name>/. If the run stops, start it again: it continues.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from lookingportrait.face import landmarks, NoFaceError
from lookingportrait.export import export


def square_crop(img, lmk, zoom, shift_y, work_px):
    """Square around the face (with hair and shoulders), padded if it goes past the photo."""
    x0, y0 = lmk.min(0)
    x1, y1 = lmk.max(0)
    face = max(x1 - x0, y1 - y0)
    side = int(round(face * zoom))
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2 + shift_y * face
    left, top = int(round(cx - side / 2)), int(round(cy - side / 2))
    pad = max(0, -left, -top, left + side - img.shape[1], top + side - img.shape[0])
    if pad:
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        left += pad
        top += pad
    sq = img[top:top + side, left:left + side]
    return cv2.resize(sq, (work_px, work_px), interpolation=cv2.INTER_AREA if side > work_px else cv2.INTER_CUBIC)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photo", type=Path, help="portrait photo (jpg/png/webp), face looking at the camera")
    p.add_argument("--name", help="output name (default: file name)")
    p.add_argument("--alt", default="", help="text for screen readers, e.g. 'Portrait von Anna'")
    p.add_argument("--grid", type=int, default=7, help="frames per row/column (7 = 49 frames)")
    p.add_argument("--size", type=int, default=720, help="pixel size of one frame in the export")
    p.add_argument("--quality", type=int, default=80, help="WebP quality 1-100")
    p.add_argument("--yaw", type=float, default=16, help="max head turn left/right in degrees")
    p.add_argument("--pitch", type=float, default=12, help="max head tilt up/down in degrees")
    p.add_argument("--eye-x", type=float, default=14, help="eye movement left/right (0-20)")
    p.add_argument("--eye-y", type=float, default=9, help="eye movement up/down (0-15)")
    p.add_argument("--zoom", type=float, default=2.6, help="crop size relative to the face (bigger = more shoulders)")
    p.add_argument("--shift-y", type=float, default=-0.12, help="move the crop up (-) or down (+), share of face size")
    p.add_argument("--device", default="auto", help="auto | cpu | cuda | mps")
    p.add_argument("--out", type=Path, default=Path("dist"))
    p.add_argument("--work", type=Path, default=Path("work"))
    p.add_argument("--fresh", action="store_true", help="ignore cached frames")
    p.add_argument("--preview", action="store_true", help="quick 3x3 grid to check crop and direction")
    a = p.parse_args()

    if a.preview:
        a.grid = 3
    if a.grid < 2:
        sys.exit("--grid must be 2 or more")
    name = a.name or re.sub(r"[^a-z0-9-]+", "-", a.photo.stem.lower()).strip("-") or "portrait"
    if a.preview:
        name += "-preview"

    img = cv2.imread(str(a.photo))
    if img is None:
        sys.exit(f"Cannot read {a.photo}")
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    try:
        lmk = landmarks(img)
        work_img = square_crop(img, lmk, a.zoom, a.shift_y, 1024)
        lmk = landmarks(work_img)
    except NoFaceError as e:
        sys.exit(str(e))

    settings = {k: getattr(a, k) for k in ("grid", "yaw", "pitch", "eye_x", "eye_y", "zoom", "shift_y")}
    settings["photo"] = str(a.photo.resolve())
    frames = a.work / name
    frames.mkdir(parents=True, exist_ok=True)
    stamp = frames / "settings.json"
    if a.fresh or not stamp.exists() or json.loads(stamp.read_text()) != settings:
        for f in frames.glob("*.png"):
            f.unlink()
        stamp.write_text(json.dumps(settings, indent=2))
    cv2.imwrite(str(frames / "source.png"), cv2.cvtColor(work_img, cv2.COLOR_RGB2BGR))

    from lookingportrait.render import Renderer  # heavy import, only now
    r = Renderer(work_img, lmk, a.device)
    n = a.grid
    todo = [(i, j) for i in range(n) for j in range(n) if not (frames / f"{i}_{j}.png").exists()]
    print(f"{name}: {n}x{n} frames on {r.device}, {len(todo)} to render", flush=True)
    t0 = time.time()
    for k, (i, j) in enumerate(todo, 1):
        look_x, look_y = j / (n - 1) * 2 - 1, i / (n - 1) * 2 - 1
        out = r.render(look_x, look_y, a.yaw, a.pitch, a.eye_x, a.eye_y)
        tmp = frames / f"{i}_{j}.tmp.png"
        cv2.imwrite(str(tmp), cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
        tmp.replace(frames / f"{i}_{j}.png")  # atomic: a stopped run never leaves a broken frame
        left = (time.time() - t0) / k * (len(todo) - k)
        print(f"  [{k}/{len(todo)}] {i}_{j}  ~{left:.0f}s left", flush=True)

    m = export(frames, a.out / name, name, n, a.size, a.quality, a.alt, {"settings": settings})
    print(f"\nDone: {a.out / name}/  ({m['bytes'] / 1e6:.1f} MB sprite)")
    print(f"  open {a.out / name}/standalone.html to test")


if __name__ == "__main__":
    main()
