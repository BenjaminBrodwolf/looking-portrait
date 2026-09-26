"""Builds the web export: sprite sheet, JS, demo page, embed snippet, single-file page."""
import base64
import html
import io
import json
from pathlib import Path

from PIL import Image

from .paths import WEB


def sprite(frames_dir: Path, grid: int, size: int, quality: int) -> bytes:
    sheet = Image.new("RGB", (grid * size, grid * size))
    for r in range(grid):
        for c in range(grid):
            im = Image.open(frames_dir / f"{r}_{c}.png").convert("RGB").resize((size, size), Image.LANCZOS)
            sheet.paste(im, (c * size, r * size))
    buf = io.BytesIO()
    sheet.save(buf, "WEBP", quality=quality, method=6)
    return buf.getvalue()


def tag(src: str, grid: int, alt: str) -> str:
    return f'<looking-portrait src="{html.escape(src)}" grid="{grid}" alt="{html.escape(alt)}"></looking-portrait>'


PAGE = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title}</title>
<style>
:root{{--bg:#eceee9;--ink:#1d2320;--muted:#5d6661;box-sizing:border-box;
  padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#1a1d1b;--ink:#eef0ec;--muted:#9aa39e}}}}
:root[data-theme="dark"]{{--bg:#1a1d1b;--ink:#eef0ec;--muted:#9aa39e}}
*,*::before,*::after{{box-sizing:inherit}}
html,body{{height:100%;margin:0}}
body{{background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;display:grid;place-items:center}}
main{{display:grid;justify-items:center;gap:1.25rem;padding:1.5rem;width:100%}}
looking-portrait{{width:min(78vmin,560px);border-radius:50%;box-shadow:0 30px 60px -30px rgba(0,0,0,.35)}}
p{{margin:0;color:var(--muted);text-align:center}}
</style>
</head>
<body>
<main>
{tag}
<p>Beweg die Maus oder tipp irgendwo hin.</p>
</main>
{script}
</body>
</html>
"""


def export(frames_dir: Path, out_dir: Path, name: str, grid: int, size: int, quality: int, alt: str, meta: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    js = (WEB / "looking-portrait.js").read_text(encoding="utf-8")
    inline_js = js.replace("</script", "<\\/script")  # safe inside an inline <script> block
    data = sprite(frames_dir, grid, size, quality)
    sprite_name = f"{name}.webp"
    (out_dir / sprite_name).write_bytes(data)
    (out_dir / "looking-portrait.js").write_text(js, encoding="utf-8")

    # 1) demo page next to the files
    (out_dir / "index.html").write_text(
        PAGE.format(title=html.escape(alt or name), tag=tag(sprite_name, grid, alt),
                    script='<script src="looking-portrait.js" defer></script>'), encoding="utf-8")

    # 2) one single file, everything inlined (for quick sharing / testing)
    data_uri = "data:image/webp;base64," + base64.b64encode(data).decode()
    (out_dir / "standalone.html").write_text(
        PAGE.format(title=html.escape(alt or name), tag=tag(data_uri, grid, alt),
                    script=f"<script>\n{inline_js}\n</script>"), encoding="utf-8")

    # 3) snippet for a CMS code block (WordPress / Bricks / Webflow …): only the sprite must be uploaded
    snippet = (
        "<!-- looking-portrait: 1) upload " + sprite_name + "  2) put its URL in src  3) set the size with CSS -->\n"
        + tag("SPRITE-URL/" + sprite_name, grid, alt).replace('grid=', 'style="width:100%;max-width:480px" grid=', 1)
        + f"\n<script>\n{inline_js}\n</script>\n"
    )
    (out_dir / "embed.html").write_text(snippet, encoding="utf-8")

    manifest = {"name": name, "sprite": sprite_name, "grid": grid, "frame_size": size, "bytes": len(data), **meta}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
