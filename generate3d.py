#!/usr/bin/env python3
"""
3D variant: one photo -> a 3D model whose head turns to the pointer in the browser.

    python generate3d.py fotos/anna.jpg                 ->  dist3d/anna/   (open index.html over a web server)
    python generate3d.py fotos/anna.jpg --name anna3d --out dist3d --size 1600
    python generate3d.py links.mp4 --video rechts.mp4 --name anna-keys     (key models from AI video clips, see docs)

About 10 s on a normal CPU. No GPU, no LivePortrait. Tools: Depth Anything V2 Small, MediaPipe,
MODNet, OpenCV (all Apache-2.0, OK for commercial use). The first run downloads about 125 MB.
"""
import argparse
import re
from pathlib import Path

from lookingportrait import head3d
from lookingportrait.api3d import write_pages


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo", type=Path)
    ap.add_argument("--name", help="name of the export folder (default: name of the photo)")
    ap.add_argument("--out", type=Path, default=Path("dist3d"))
    ap.add_argument("--size", type=int, default=1600, help="longest side of the texture in pixels")
    ap.add_argument("--video", type=Path, nargs="+", help="clips (e.g. Wan 2.2) where the head turns, each starting at the photo's pose: key models from their frames")
    ap.add_argument("--step", type=float, default=4.0, help="with --video: one key model about every N degrees")
    ap.add_argument("--limit", type=float, default=28.0, help="with --video: biggest turn in degrees")
    ap.add_argument("--alt", default="", help="text for screen readers")
    a = ap.parse_args()
    name = re.sub(r"[^a-z0-9-]+", "-", (a.name or a.photo.stem).lower()).strip("-")[:60] or "kopf"
    d = a.out / name
    if a.video:   # the "photo" argument and --video are clips with a turning head: their frames become key models
        meta = head3d.build_keys([a.photo] + a.video if a.photo.suffix.lower() in (".mp4", ".mov", ".webm") else a.video, d, name,
                                 step=a.step, limit=a.limit, max_side=a.size)
    else:
        meta = head3d.build(a.photo, d, name, max_side=a.size)
    if a.alt:
        import json
        meta["alt"] = a.alt
        (d / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    write_pages(d, meta)
    print(f"✓ {d}/   Ansehen: (cd {d} && python -m http.server 8000) und http://localhost:8000 öffnen")


if __name__ == "__main__":
    main()
