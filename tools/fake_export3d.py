#!/usr/bin/env python3
"""
Fake 3D export without any AI: a grey ball (dome depth) with a red dot on its tip, on a blue wall.
The browser test (tools/test_3d.js) moves the mouse and reads where the red dot went.

  python tools/fake_export3d.py [--out dist-test]      ->  dist-test/fake3d/
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lookingportrait.api3d import write_pages  # noqa: E402

W, H = 600, 400


def one(out: Path, name: str, dot: float = 0.0) -> dict:
    """One ball model. dot = how far the red nose dot sits beside the middle, in pixels (a turned head)."""
    out.mkdir(parents=True, exist_ok=True)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy, r = 300, 170, 110
    d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / r ** 2
    ball = d2 < 1
    body = (yy > 250) & (np.abs(xx - cx) < 220)
    depth = np.where(ball, 0.35 + 0.65 * np.sqrt(np.clip(1 - d2, 0, 1)), 0.25).astype(np.float32)
    alpha = (ball | body | ((np.abs(xx - cx) < 40) & (yy > cy) & (yy <= 250))).astype(np.float32)
    weight = np.clip(1 - (yy - 260) / 60, 0, 1)
    rgb = np.zeros((H, W, 3), np.uint8)
    rgb[...] = (40, 60, 200)                       # wall: blue
    rgb[alpha > 0] = (128, 128, 128)               # person: grey
    rgb[((xx - cx - dot) ** 2 + (yy - cy) ** 2) < 14 ** 2] = (255, 0, 0)   # nose tip: red
    q = lambda x: np.clip(x * 255 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(np.dstack([q(depth), q(weight), q(alpha)])).save(out / f"{name}-maps.png")
    Image.fromarray(np.dstack([rgb, q(alpha)])).save(out / f"{name}-person.webp", lossless=True, exact=True)
    bg = np.zeros((H, W, 3), np.uint8); bg[...] = (40, 60, 200)
    Image.fromarray(bg).save(out / f"{name}-bg.webp", lossless=True)
    Image.fromarray(rgb).save(out / f"{name}-poster.webp", lossless=True)
    return {"kind": "3d", "version": 1, "name": name, "width": W, "height": H,
            "person": f"{name}-person.webp", "background": f"{name}-bg.webp", "maps": f"{name}-maps.png", "poster": f"{name}-poster.webp",
            "depth_range": 0.3, "nose_depth": 1.0,
            "face": {"x": cx / W, "y": cy / H, "width": 2 * r / W, "chin": (cy + r) / H, "top": (cy - r) / H},
            "pivot": {"x": cx / W, "y": (cy + 0.7 * r) / H, "back": 0.2},
            "nose": {"x": (cx + dot) / W, "y": cy / H},
            "player": {"yaw": 20, "pitch": 12, "ease": 0.06, "parallax": 0.25, "depth": 1.0, "light": 0.5},
            "made": {"at": "2026-01-01T00:00:00Z", "seconds": 0, "tools": ["fake"]}}


def build(photo, out: Path, name: str, **_) -> dict:
    """Same call as lookingportrait.head3d.build / build_keys (a list of clips), so the API test can use it as the builder."""
    meta = one(out, name)
    if isinstance(photo, list):                    # clips: pretend to make key models at −10°, 0°, +10°
        keys = []
        for i, yaw in enumerate((-10, 0, 10)):
            m = one(out, f"{name}-k{i}", dot=0.2 * W * np.sin(np.radians(yaw)))   # the nose is 0.2 widths in front of the pivot
            keys.append({**{f: m[f] for f in ("person", "background", "maps", "depth_range", "nose_depth", "face", "pivot", "nose")}, "yaw": yaw, "pitch": 0})
        meta["keys"], meta["rest"] = keys, 1
    (out / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("dist-test"))
    a = ap.parse_args()
    d = a.out / "fake3d"
    write_pages(d, build(None, d, "fake3d"))
    print(f"✓ {d}/")
    d = a.out / "fake3d-keys"                      # the same ball as 3 key models at −10°, 0°, +10°
    write_pages(d, build([], d, "fake3d-keys"))
    print(f"✓ {d}/")
