"""Builds the web export: sprite sheet, JS, demo page, embed snippet, single-file page."""
import base64
import html
import io
import json
from pathlib import Path

from PIL import Image

from . import storage
from .paths import WEB

# More faces than the smile ("Mimik"): name -> how the browser shows it (ms to start / stop; once = a short
# gesture that ends by itself after so many ms). The frames are made in render.py (Renderer._express).
EXPRESSIONS = {"brauen": {"in": 300, "out": 500}, "zwinkern": {"in": 230, "out": 330, "once": 650},
               "skeptisch": {"in": 450, "out": 600}}
# Stronger, funny faces (web site gallery: shown when the torch shines on a painting). Made only when asked
# by name: "alle" and the editors do not include them. On some faces they smear (try one frame first).
MORE_EXPRESSIONS = {"augenauf": {"in": 260, "out": 450}, "schreck": {"in": 220, "out": 500}, "schielen": {"in": 350, "out": 450},
                    "kuss": {"in": 350, "out": 500}, "schmollen": {"in": 450, "out": 600}, "traurig": {"in": 450, "out": 600}, "boese": {"in": 350, "out": 600}, "grinsen": {"in": 350, "out": 550}}


def expressions(text) -> list[str]:
    """"brauen, zwinkern" or a list -> the known names, in the fixed order. "alle" = all of them."""
    names = text if isinstance(text, (list, tuple)) else str(text or "").replace(",", " ").split()
    if "alle" in names or "all" in names:
        return list(EXPRESSIONS)
    return [k for k in (*EXPRESSIONS, *MORE_EXPRESSIONS) if k in names]


def frame_size(frames_dir: Path, max_side: int) -> tuple[int, int]:
    """Size of one exported frame: the rendered size, scaled down to max_side, never up (upscaling only blurs)."""
    w, h = Image.open(frames_dir / "0_0.png").size
    f = min(1.0, max_side / max(w, h))
    return max(1, round(w * f)), max(1, round(h * f))


def sprite(frames_dir: Path, grid: int, w: int, h: int, quality: int, kind: str = "") -> bytes:
    """All frames of one kind in one image. kind "" = the normal frames, "smile_" = smile frames."""
    sheet = Image.new("RGB", (grid * w, grid * h))
    for r in range(grid):
        for c in range(grid):
            im = Image.open(frames_dir / f"{kind}{r}_{c}.png").convert("RGB")
            if im.size != (w, h):
                im = im.resize((w, h), Image.LANCZOS)
            sheet.paste(im, (c * w, r * h))
    return webp(sheet, quality)


def blink_sprite(frames_dir: Path, grid: int, w: int, h: int, box, quality: int, scale: float = 0.5) -> bytes:
    """
    Eye strips with closed eyes, at half size, with transparency: only the eyes are visible,
    so the browser lays the strip over the open frame. A blink is short, half size is enough.
    """
    import numpy as np
    bx, by, bw, bh = box
    sw, sh = max(1, round(bw * scale)), max(1, round(bh * scale))
    sheet = Image.new("RGBA", (grid * sw, grid * sh), (0, 0, 0, 0))
    for r in range(grid):
        for c in range(grid):
            im = Image.open(frames_dir / f"blink_{r}_{c}.png").convert("RGB")
            a = Image.fromarray(np.load(frames_dir / f"blink_alpha_{r}_{c}.npy"))
            im.putalpha(a.resize(im.size, Image.BILINEAR))
            if im.size != (w, h):
                im = im.resize((w, h), Image.LANCZOS)
            sheet.paste(im.crop((bx, by, bx + bw, by + bh)).resize((sw, sh), Image.LANCZOS), (c * sw, r * sh))
    return webp(sheet, quality)


def flow_sprite(frames_dir: Path, grid: int, w: int, h: int, down: int = 4):
    """
    Motion of every frame against the middle frame (optical flow), small (1/down size), so the
    browser can compute smooth in-between frames. Red = x motion, green = y motion,
    128 = no motion, ±127 = ±flow_max pixels. Returns (webp bytes, flow_max in frame pixels).
    """
    import cv2
    import numpy as np
    load = lambda r, c: cv2.cvtColor(np.array(Image.open(frames_dir / f"{r}_{c}.png").convert("RGB").resize((w, h), Image.LANCZOS)),
                                     cv2.COLOR_RGB2GRAY)
    mid = grid // 2
    imgs = {(r, c): load(r, c) for r in range(grid) for c in range(grid)}
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    sw, sh = max(1, w // down), max(1, h // down)
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))

    def step(G, a, b):
        # Flow between NEIGHBOUR frames (small motion, so optical flow is accurate), chained onto
        # the flow of frame a: G_b(p) = G_a(p) + F_ab(p + G_a(p)). Flow straight from the middle
        # to a far frame is much less exact and gives ghosts and speed jumps at the grid lines.
        f = cv2.GaussianBlur(dis.calc(imgs[a], imgs[b], None), (0, 0), 2)  # a(p) ~ b(p + f(p))
        return G + cv2.remap(f, gx + G[..., 0], gy + G[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    out = sorted(range(grid), key=lambda i: abs(i - mid))[1:]  # from the middle outwards
    G = {(mid, mid): np.zeros((h, w, 2), np.float32)}
    for c in out:  # along the middle row ...
        p = c - 1 if c > mid else c + 1
        G[mid, c] = step(G[mid, p], (mid, p), (mid, c))
    for c in range(grid):  # ... then up and down every column
        for r in out:
            p = r - 1 if r > mid else r + 1
            G[r, c] = step(G[p, c], (p, c), (r, c))
    flows = {k: cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA) for k, f in G.items()}
    fmax = float(np.ceil(max(np.abs(f).max() for f in flows.values()) + 1e-6))
    sheet = np.full((grid * sh, grid * sw, 3), 128, np.uint8)
    for (r, c), f in flows.items():
        q = np.clip(np.round(128 + f / fmax * 127), 1, 255).astype(np.uint8)
        sheet[r * sh:(r + 1) * sh, c * sw:(c + 1) * sw, :2] = q
    buf = io.BytesIO()
    Image.fromarray(sheet).save(buf, "WEBP", lossless=True, quality=100, method=6)
    return buf.getvalue(), fmax


def _flow_sheet(flows: dict, grid: int, sw: int, sh: int):
    """Flow fields (frame pixels) -> lossless WebP sheet: red = x, green = y, 128 = no motion."""
    import numpy as np
    fmax = float(np.ceil(max(np.abs(f).max() for f in flows.values()) + 1e-6)) or 1.0
    sheet = np.full((grid * sh, grid * sw, 3), 128, np.uint8)
    for (r, c), f in flows.items():
        q = np.clip(np.round(128 + f / fmax * 127), 1, 255).astype(np.uint8)
        sheet[r * sh:(r + 1) * sh, c * sw:(c + 1) * sw, :2] = q
    buf = io.BytesIO()
    Image.fromarray(sheet).save(buf, "WEBP", lossless=True, quality=100, method=6)
    return buf.getvalue(), fmax


def smile_flow_sprite(frames_dir: Path, grid: int, w: int, h: int, down: int = 4, kind: str = "smile_"):
    """
    For every frame: where each point of its smile frame comes from in the normal frame
    (smile(x) ~ open(x + S(x))). The browser bends both frames to the same in-between shape,
    so the mouth grows into the smile instead of fading (no double lips).
    """
    import cv2
    import numpy as np
    load = lambda f: cv2.cvtColor(np.array(Image.open(frames_dir / f).convert("RGB").resize((w, h), Image.LANCZOS)),
                                  cv2.COLOR_RGB2GRAY)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    sw, sh = max(1, w // down), max(1, h // down)
    flows = {}
    for r in range(grid):
        for c in range(grid):
            f = cv2.GaussianBlur(dis.calc(load(f"{kind}{r}_{c}.png"), load(f"{r}_{c}.png"), None), (0, 0), 3)
            flows[r, c] = cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA)
    return _flow_sheet(flows, grid, sw, sh)


# MediaPipe face mesh: upper and lower lid line of each eye, from corner to corner
_LIDS = (([33, 246, 161, 160, 159, 158, 157, 173, 133], [33, 7, 163, 144, 145, 153, 154, 155, 133]),
         ([362, 398, 384, 385, 386, 387, 388, 466, 263], [362, 382, 381, 380, 374, 373, 390, 249, 263]))


def eye_lids(frames_dir: Path, grid: int, w: int, h: int):
    """
    Eye outlines of every frame, in frame pixels, for the live blink. Per frame and eye: the
    left and right corner x, then the upper and the lower lid y at 9 even steps between the
    corners (20 numbers per eye, 40 per frame, frames row by row). None if no face is found.
    """
    import numpy as np
    from .face import landmarks, NoFaceError

    def one(r, c):
        img = np.array(Image.open(frames_dir / f"{r}_{c}.png").convert("RGB").resize((w, h), Image.LANCZOS))
        try:
            p = landmarks(img)
        except NoFaceError:
            return None
        out = []
        for up, lo in sorted(_LIDS, key=lambda e: p[e[0][0], 0]):
            U, L = p[up][:, :2], p[lo][:, :2]
            U, L = U[np.argsort(U[:, 0])], L[np.argsort(L[:, 0])]
            xs = np.linspace(U[0, 0], U[-1, 0], 9)
            out += [U[0, 0], U[-1, 0], *np.interp(xs, U[:, 0], U[:, 1]), *np.interp(xs, L[:, 0], L[:, 1])]
        return out

    mid = grid // 2
    ref = one(mid, mid)
    if ref is None:
        return None
    vals = []
    for r in range(grid):
        for c in range(grid):
            vals += (one(r, c) or ref) if (r, c) != (mid, mid) else ref
    return " ".join(f"{v:.1f}" for v in vals)

def blink_box(frames_dir: Path, grid: int, w: int, h: int, pad: int = 4):
    """Smallest box (in export pixels) that holds the eye change of every blink frame."""
    import numpy as np
    m = None
    for r in range(grid):
        for c in range(grid):
            a = np.load(frames_dir / f"blink_alpha_{r}_{c}.npy") > 3
            m = a if m is None else (m | a)
    ys, xs = np.nonzero(m)
    if not len(xs):
        return None
    fx, fy = w / m.shape[1], h / m.shape[0]
    x0, y0 = max(0, int(xs.min() * fx) - pad), max(0, int(ys.min() * fy) - pad)
    x1, y1 = min(w, int((xs.max() + 1) * fx) + pad + 1), min(h, int((ys.max() + 1) * fy) + pad + 1)
    return x0, y0, x1 - x0, y1 - y0


def webp(im: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    return buf.getvalue()


def tag(src: str, grid: int, alt: str, layout: dict, poster: str | None = None, style: str = "",
        extras: dict | None = None, player: dict | None = None, body: dict | None = None,
        mimik: dict | None = None, video: str | None = None, crop: list | None = None) -> str:
    a = [f'src="{html.escape(src)}"', f'grid="{grid}"']
    for k, v in (extras or {}).items():
        a.append(f'{k}="{html.escape(v)}"')
    if poster:
        rw, rh = layout["ratio"]
        a += [f'poster="{html.escape(poster)}"', f'ratio="{rw}/{rh}"',
              'patch="' + " ".join(f"{v:g}" for v in layout["patch"]) + '"']
    ex, ey = layout["eye"]
    a += [f'eye-x="{ex:g}"', f'eye-y="{ey:g}"']
    if body:  # body mode: src = where body.json is (the model of hair, shoulders and wall)
        a += [f'body-src="{html.escape(body["src"])}"', 'body-patch="' + " ".join(f"{v:g}" for v in body["patch"]) + '"',
              f'body-gaze="{1 if body.get("gaze") else 0}"']
    if mimik:  # more faces than the smile: name -> pictures (the browser loads one only when the page uses it)
        a.append(f"mimik='{html.escape(json.dumps(mimik, separators=(',', ':')), quote=False).replace(chr(39), '&#39;')}'")
    if video:  # the video it plays on a trigger; for a square portrait: where the square sits in the video
        a.append(f'video="{html.escape(video)}"')
        if crop and not poster:
            a.append('video-box="' + " ".join(f"{v:g}" for v in crop) + '"')
    for k, v in (player or {}).items():  # the feel tuned in the editor
        a.append(f'{k}="{html.escape(f"{v:g}" if isinstance(v, float) else str(v))}"')
    a.append(f'alt="{html.escape(alt)}"')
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
           layout: dict, meta: dict, mimik: list[str] | tuple = ()) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    old = {}
    if (out_dir / "manifest.json").exists():  # keep what was tuned in the editor
        try:
            old = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        except ValueError:
            pass
    w, h = frame_size(frames_dir, size)
    data = sprite(frames_dir, grid, w, h, quality)
    sprite_name = f"{name}.webp"
    (out_dir / sprite_name).write_bytes(data)

    # extras: eye strip for blinking, smile frames for hover. Loaded by the browser after the main sprite.
    extra = {}  # attribute -> (file name, bytes) or plain value
    lids = eye_lids(frames_dir, grid, w, h) if grid % 2 == 1 else None
    if lids:  # live lids in the browser: sharp, no eye strip needed
        extra["lids"] = lids
    elif (frames_dir / "blink_0_0.png").exists():
        box = blink_box(frames_dir, grid, w, h)
        if box:
            extra["blink"] = (f"{name}-blink.webp", blink_sprite(frames_dir, grid, w, h, box, quality))
            extra["blink-box"] = " ".join(map(str, box))
    if grid % 2 == 1:  # smooth in-between frames in the browser (needs a middle frame)
        data_f, fmax = flow_sprite(frames_dir, grid, w, h)
        extra["flow"] = (f"{name}-flow.webp", data_f)
        extra["flow-max"] = f"{fmax:g}"
        # The frames in the sprite are small (--size). The middle frame is kept once more in the size it was rendered in:
        # the browser adds its fine detail to every pose (player attribute detail), so the face is as sharp as the photo.
        mid = Image.open(frames_dir / f"{grid // 2}_{grid // 2}.png").convert("RGB")
        if mid.width >= w * 1.15:
            extra["detail"] = (f"{name}-detail.webp", webp(mid, max(quality, 90)))
    if (frames_dir / "smile_0_0.png").exists():
        extra["smile"] = (f"{name}-smile.webp", sprite(frames_dir, grid, w, h, quality, "smile_"))
        data_s, smax = smile_flow_sprite(frames_dir, grid, w, h)
        extra["smile-flow"] = (f"{name}-smile-flow.webp", data_s)
        extra["smile-flow-max"] = f"{smax:g}"
    for v in extra.values():
        if isinstance(v, tuple):
            (out_dir / v[0]).write_bytes(v[1])
    # more expressions: each one is a second "smile" (frames + motion). The browser loads one only when it is used.
    faces, face_bytes = {}, 0
    for key in mimik:
        if grid % 2 == 0 or not (frames_dir / f"x-{key}_0_0.png").exists():
            continue
        img = sprite(frames_dir, grid, w, h, quality, f"x-{key}_")
        flow, fmax = smile_flow_sprite(frames_dir, grid, w, h, kind=f"x-{key}_")
        faces[key] = {"img": f"{name}-x-{key}.webp", "flow": f"{name}-x-{key}-flow.webp", "flow-max": f"{fmax:g}",
                      "bytes": len(img) + len(flow), **{**EXPRESSIONS, **MORE_EXPRESSIONS}[key]}
        (out_dir / faces[key]["img"]).write_bytes(img)
        (out_dir / faces[key]["flow"]).write_bytes(flow)

    poster_png = frames_dir / "poster.png"
    poster_name = None
    if poster_png.exists():  # hero mode: the full photo behind the moving head
        poster_name = f"{name}-poster.webp"
        (out_dir / poster_name).write_bytes(webp(Image.open(poster_png).convert("RGB"), max(quality, 85)))

    manifest = {"name": name, "alt": alt or old.get("alt", ""), "sprite": sprite_name, "poster": poster_name,
                "grid": grid, "frame_size": [w, h], "bytes": len(data),
                "extras": {k: v[0] if isinstance(v, tuple) else v for k, v in extra.items()},
                "extra_bytes": sum(len(v[1]) for v in extra.values() if isinstance(v, tuple)), **layout, **meta}
    if faces:
        manifest["mimik"] = faces
    if old.get("player"):
        manifest["player"] = old["player"]
    if old.get("video") and (out_dir / str(old["video"].get("file", "-"))).is_file():  # the video it plays on a trigger
        manifest["video"] = old["video"]
    if old.get("mask") and "mask" not in manifest and (out_dir / old["mask"]).exists():
        manifest["mask"] = old["mask"]
    for k in ("variant_of", "created_at"):  # set by the editor when it made this head as a variant
        if old.get(k) and k not in manifest:
            manifest[k] = old[k]
    write_pages(out_dir, manifest)
    # images of an earlier export under another name (a variant starts as a copy, or the head was renamed)
    used = {sprite_name, poster_name, *(v[0] for v in extra.values() if isinstance(v, tuple)),
            *(f[k] for f in faces.values() for k in ("img", "flow"))}
    for f in out_dir.glob("*.webp"):
        if f.name not in used:
            f.unlink()
    return manifest


BODY_SCRIPTS = ("looking-portrait-3d.js", "looking-portrait-body.js")  # loaded by looking-portrait.js when body mode is on
_MIME = {".webp": "image/webp", ".png": "image/png", ".json": "application/json"}


def body_inline(out_dir: Path, body: dict) -> str:
    """body.json with its pictures inside, as one data: URL (for the single-file page)."""
    meta = json.loads((out_dir / body["meta"]).read_text(encoding="utf-8"))
    uri = lambda f: f"data:{_MIME[Path(f).suffix]};base64," + base64.b64encode((out_dir / f).read_bytes()).decode()
    for k in ("person", "background", "maps"):
        meta[k] = uri(meta[k])
    if meta.get("eye_tex"):
        meta["eye_tex"]["file"] = uri(meta["eye_tex"]["file"])
    return "data:application/json;base64," + base64.b64encode(json.dumps(meta).encode()).decode()


def write_pages(out_dir: Path, manifest: dict) -> None:
    """
    manifest.json, looking-portrait.js and the three HTML files, from the manifest and the images
    next to it. The editor calls this after saving, so index.html and embed.html carry the tuned values.
    """
    storage.ensure(out_dir)  # standalone.html packs the images: they must be the real files
    js = (WEB / "looking-portrait.js").read_text(encoding="utf-8")
    inline_js = js.replace("</script", "<\\/script")  # safe inside an inline <script> block
    (out_dir / "looking-portrait.js").write_text(js, encoding="utf-8")
    m = manifest
    body = m.get("body") if m.get("body") and (out_dir / m["body"].get("meta", "-")).is_file() else None
    body_js = ""
    for f in BODY_SCRIPTS:  # next to looking-portrait.js, which loads them only when body mode is on
        if body:
            code = (WEB / f).read_text(encoding="utf-8")
            (out_dir / f).write_text(code, encoding="utf-8")
            body_js += code.replace("</script", "<\\/script") + "\n"
        else:
            (out_dir / f).unlink(missing_ok=True)
    inline_js = body_js + inline_js
    battr = lambda src: dict(body, src=src) if body else None
    name, grid, alt, player = m["name"], m["grid"], m.get("alt", ""), m.get("player") or {}
    layout = {k: m[k] for k in ("eye", "ratio", "patch")}
    sprite_name, poster_name = m["sprite"], m.get("poster")
    ex = m.get("extras") or {}
    extra_files = [ex[k] for k in ("blink", "smile", "flow", "smile-flow", "detail") if ex.get(k)]
    faces = {k: {a: b for a, b in f.items() if a != "bytes"} for k, f in (m.get("mimik") or {}).items()
             if (out_dir / f["img"]).is_file() and (out_dir / f["flow"]).is_file()}
    video = (m.get("video") or {}).get("file")
    video = video if video and (out_dir / video).is_file() else None
    at = lambda pre: {"mimik": {k: dict(f, img=pre + f["img"], flow=pre + f["flow"]) for k, f in faces.items()},
                      "video": pre + video if video else None, "crop": m.get("crop")}

    def uri(f):
        return "data:image/webp;base64," + base64.b64encode((out_dir / f).read_bytes()).decode()

    def extras(fn=lambda f: f):
        return {k: (fn(v) if k in ("blink", "smile", "flow", "smile-flow", "detail") else v) for k, v in ex.items()}

    # 1) demo page next to the files
    (out_dir / "index.html").write_text(
        PAGE.format(title=html.escape(alt or name),
                    tag=tag(sprite_name, grid, alt, layout, poster_name, extras=extras(), player=player,
                            body=battr(body["meta"]) if body else None, **at("")),
                    script='<script src="looking-portrait.js" defer></script>'), encoding="utf-8")

    # 2) one single file, everything inlined (for quick sharing / testing). Without the extra faces and the video:
    #    they would make the file several times bigger
    (out_dir / "standalone.html").write_text(
        PAGE.format(title=html.escape(alt or name),
                    tag=tag(uri(sprite_name), grid, alt, layout, poster_name and uri(poster_name),
                            extras=extras(uri), player=player, body=battr(body_inline(out_dir, body)) if body else None),
                    script=f"<script>\n{inline_js}\n</script>"), encoding="utf-8")

    # 3) snippet for a CMS code block (WordPress / Bricks / Webflow …): only the images must be uploaded
    files = ", ".join([sprite_name] + ([poster_name] if poster_name else []) + extra_files + (body["files"] if body else [])
                      + [f[k] for f in faces.values() for k in ("img", "flow")] + ([video] if video else []))
    snippet = (
        f"<!-- looking-portrait: 1) upload {files}  2) put their URLs in src/poster  3) set the size with CSS -->\n"
        + tag("IMAGE-URL/" + sprite_name, grid, alt, layout, poster_name and "IMAGE-URL/" + poster_name,
              style="width:100%" if poster_name else "width:100%;max-width:480px",
              extras=extras(lambda f: "IMAGE-URL/" + f), player=player, body=battr("IMAGE-URL/" + body["meta"]) if body else None,
              **at("IMAGE-URL/"))
        + f"\n<script>\n{inline_js}\n</script>\n"
    )
    (out_dir / "embed.html").write_text(snippet, encoding="utf-8")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
