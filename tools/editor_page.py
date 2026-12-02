#!/usr/bin/env python3
"""
One HTML file: the editor with one head built in. For trying the settings without Python,
e.g. on another computer. Saving there downloads manifest.json (and the mask).

  python tools/editor_page.py dist/hero -o hero-editor.html
"""
import argparse
import base64
import json
import mimetypes
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("head", type=Path, help="export folder with manifest.json")
    p.add_argument("-o", "--out", type=Path)
    a = p.parse_args()
    m = json.loads((a.head / "manifest.json").read_text(encoding="utf-8"))
    ex = m.get("extras") or {}
    names = [m["sprite"], m.get("poster"), ex.get("blink"), ex.get("smile"), ex.get("flow"), ex.get("smile-flow"), m.get("mask")]
    files = {}
    for n in filter(None, names):
        f = a.head / n
        if f.exists():
            t = mimetypes.guess_type(n)[0] or ("image/webp" if n.endswith(".webp") else "application/octet-stream")
            files[n] = f"data:{t};base64," + base64.b64encode(f.read_bytes()).decode()
    page = (WEB / "editor.html").read_text(encoding="utf-8")
    js = (WEB / "looking-portrait.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    data = json.dumps({"manifest": m, "files": files}).replace("</", "<\\/")
    page = page.replace('<script src="looking-portrait.js"></script>',
                        f'<script type="application/json" id="lp-preload">{data}</script>\n<script>\n{js}\n</script>')
    out = a.out or Path(f"{m['name']}-editor.html")
    out.write_text(page, encoding="utf-8")
    print(f"{out}  ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
