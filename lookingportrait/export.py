"""Builds the web export: sprite sheet, JS, demo page, embed snippet, single-file page."""
import base64
import html
import io
import json
from pathlib import Path

from PIL import Image

from .paths import WEB


def frame_size(frames_dir: Path, max_side: int) -> tuple[int, int]:
    """Size of one exported frame: the rendered size, scaled down to max_side, never up (upscaling only blurs)."""
    w, h = Image.open(frames_dir / "0_0.png").size
    f = min(1.0, max_side / max(w, h))
    return max(1, round(w * f)), max(1, round(h * f))


def sprite(frames_dir: Path, grid: int, w: int, h: int, quality: int) -> bytes:
    sheet = Image.new("RGB", (grid * w, grid * h))
    for r in range(grid):
        for c in range(grid):
            im = Image.open(frames_dir / f"{r}_{c}.png").convert("RGB")
            if im.size != (w, h):
                im = im.resize((w, h), Image.LANCZOS)
            sheet.paste(im, (c * w, r * h))
    return webp(sheet, quality)


def webp(im: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    return buf.getvalue()


def tag(src: str, grid: int, alt: str, layout: dict, poster: str | None = None, style: str = "") -> str:
    a = [f'src="{html.escape(src)}"', f'grid="{grid}"']
    if poster:
        rw, rh = layout["ratio"]
        a += [f'poster="{html.escape(poster)}"', f'ratio="{rw}/{rh}"',
              'patch="' + " ".join(f"{v:g}" for v in layout["patch"]) + '"']
    ex, ey = layout["eye"]
    a += [f'eye-x="{ex:g}"', f'eye-y="{ey:g}"', f'alt="{html.escape(alt)}"']
    if style:
        a.append(f'style="{style}"')
    return "<looking-portrait " + " ".join(a) + "></looking-portrait>"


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
looking-portrait[poster]{{width:min(96vw,1400px);border-radius:12px}}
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


def export(frames_dir: Path, out_dir: Path, name: str, grid: int, size: int, quality: int, alt: str,
           layout: dict, meta: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    js = (WEB / "looking-portrait.js").read_text(encoding="utf-8")
    inline_js = js.replace("</script", "<\\/script")  # safe inside an inline <script> block
    w, h = frame_size(frames_dir, size)
    data = sprite(frames_dir, grid, w, h, quality)
    sprite_name = f"{name}.webp"
    (out_dir / sprite_name).write_bytes(data)
    (out_dir / "looking-portrait.js").write_text(js, encoding="utf-8")

    poster_png = frames_dir / "poster.png"
    poster_name = poster_data = None
    if poster_png.exists():  # hero mode: the full photo behind the moving head
        poster_name = f"{name}-poster.webp"
        poster_data = webp(Image.open(poster_png).convert("RGB"), max(quality, 85))
        (out_dir / poster_name).write_bytes(poster_data)

    def uri(b):
        return "data:image/webp;base64," + base64.b64encode(b).decode()

    # 1) demo page next to the files
    (out_dir / "index.html").write_text(
        PAGE.format(title=html.escape(alt or name), tag=tag(sprite_name, grid, alt, layout, poster_name),
                    script='<script src="looking-portrait.js" defer></script>'), encoding="utf-8")

    # 2) one single file, everything inlined (for quick sharing / testing)
    (out_dir / "standalone.html").write_text(
        PAGE.format(title=html.escape(alt or name),
                    tag=tag(uri(data), grid, alt, layout, poster_data and uri(poster_data)),
                    script=f"<script>\n{inline_js}\n</script>"), encoding="utf-8")

    # 3) snippet for a CMS code block (WordPress / Bricks / Webflow …): only the images must be uploaded
    files = sprite_name + (f" and {poster_name}" if poster_name else "")
    snippet = (
        f"<!-- looking-portrait: 1) upload {files}  2) put their URLs in src/poster  3) set the size with CSS -->\n"
        + tag("IMAGE-URL/" + sprite_name, grid, alt, layout, poster_name and "IMAGE-URL/" + poster_name,
              style="width:100%" if poster_name else "width:100%;max-width:480px")
        + f"\n<script>\n{inline_js}\n</script>\n"
    )
    (out_dir / "embed.html").write_text(snippet, encoding="utf-8")

    manifest = {"name": name, "sprite": sprite_name, "poster": poster_name, "grid": grid, "frame_size": [w, h],
                "bytes": len(data), **layout, **meta}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
