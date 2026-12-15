"""
Body mode: hat, long hair, shoulders and wall move a little with the raster head.

The raster export (generate.py) moves only a box around the head. Here a soft 3D relief of the WHOLE picture
is made next to it (the same tools as the 3D variant, head3d.py: all Apache-2.0). The browser
(web/looking-portrait-body.js) puts the raster head on that relief as a living texture.

Files written into the export folder (fixed names, listed in manifest.json "body"):
  body.json          the relief's values (head3d meta)
  body-person.webp   the picture with alpha = who is "person". The alpha is wider than in the photo:
                     it also holds the head at its far left/right/up/down frames, else a turned head is cut off.
  body-bg.webp       the wall with the person filled in
  body-maps.png      depth, turn weight, coarse person
  body-eyes.png      eye sprite for "Blick im Browser": white of the eye without iris | iris | masks
"""
import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import head3d

VERSION = 1
MAX_SIDE = 2400  # the size of the photo the render works on (generate.py --max-side): the body layer shows the photo as sharp as it is
FILES = ("body.json", "body-person.webp", "body-bg.webp", "body-maps.png", "body-eyes.png")


def clean(out: Path) -> None:
    """Remove the body files of an earlier export."""
    for f in FILES:
        (out / f).unlink(missing_ok=True)


def _union_alpha(alpha: np.ndarray, frames: Path, grid: int, patch) -> np.ndarray:
    """
    The person mask of the photo, plus where the head is in the outer raster frames.
    alpha: H x W, 0..1. patch: x, y, w, h of the raster picture as shares of the photo (may reach past it).
    """
    H, W = alpha.shape
    x, y, w, h = patch
    X0, Y0, X1, Y1 = round(x * W), round(y * H), round((x + w) * W), round((y + h) * H)
    U = None
    for i in (0, grid // 2, grid - 1):
        for j in (0, grid // 2, grid - 1):
            f = cv2.imread(str(frames / f"{i}_{j}.png"))
            if f is None:
                continue
            a = head3d.matte(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
            U = a if U is None else np.maximum(U, a)
    if U is None or X1 - X0 < 8 or Y1 - Y0 < 8:
        return alpha
    U = cv2.resize(U, (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_AREA)
    # only the head part: fade out toward the borders of the raster picture, so its edge keeps the photo's
    # mask (no step there). A border that lies on the photo's own edge needs no fade.
    hh, ww = U.shape
    yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
    big = np.float32(1e9)
    e = 0.06 * ww
    fade = np.clip(np.minimum.reduce([xx + big * (X0 <= 0), (ww - 1 - xx) + big * (X1 >= W),
                                      yy + big * (Y0 <= 0), (hh - 1 - yy) + big * (Y1 >= H)]) / e, 0, 1)
    cx0, cy0, cx1, cy1 = max(0, X0), max(0, Y0), min(W, X1), min(H, Y1)
    sub = (U * fade)[cy0 - Y0:cy1 - Y0, cx0 - X0:cx1 - X0]
    out = alpha.copy()
    out[cy0:cy1, cx0:cx1] = np.maximum(out[cy0:cy1, cx0:cx1], sub)
    return out


def _clean_white(sprite: np.ndarray, crop: np.ndarray) -> np.ndarray:
    """
    Picture 1 of the eye sprite (eyes without iris) with a clean white of the eye.
    head3d fills the place of the iris from all around: skin and lash colours get in, and grey patches show
    when the iris slides away. Here, per eye: the brightest quarter of the white that is visible in the photo,
    left and right side blended across, a little darker under the upper lid.
    sprite: h x 3w x 3 (0..1), crop: the same place of the photo, h x w x 3 (0..1).
    """
    h, w3 = sprite.shape[0], sprite.shape[1] // 3
    op, disc = sprite[:, 2 * w3:3 * w3, 0], sprite[:, 2 * w3:3 * w3, 1]
    out = sprite[:, :w3].copy()
    lum = crop.mean(2)
    cols = np.arange(w3)[None]
    nl, lab = cv2.connectedComponents((op > 0.5).astype(np.uint8))
    for k in range(1, nl):
        E = lab == k
        if E.sum() < 30:
            continue
        ys, xs = np.nonzero(E)
        iris = (disc > 0.5) & (np.abs(cols - xs.mean()) < (xs.max() - xs.min() + 1))
        iy, ix = np.nonzero(iris)
        r = float(np.sqrt(len(ix) / np.pi)) if len(ix) else 0.0
        cx = float(ix.mean()) if len(ix) else float(xs.mean())
        k_far = 2 * int(r * 0.25) + 3
        far = cv2.dilate((disc > 0.3).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_far, k_far))).astype(bool)
        keep = E & ~far                                   # the white that stays as in the photo
        near = E & (disc < 0.15)                          # all white, also next to the iris: for the colour

        def colour(mask):
            if mask.sum() < 4:
                return None
            t = np.percentile(lum[mask], 75)
            return crop[mask & (lum >= t)].mean(0)

        cl, cr = colour(near & (cols < cx)), colour(near & (cols >= cx))
        if cl is None and cr is None:
            continue
        cl = cr if cl is None else cl
        cr = cl if cr is None else cr
        if cl.mean() < 0.8 * cr.mean():                   # a side with almost no white gives lash shadow
            cl = cr * 0.92
        if cr.mean() < 0.8 * cl.mean():
            cr = cl * 0.92
        t = np.clip((np.arange(w3) - (cx - 1.6 * r)) / (3.2 * r + 1e-6), 0, 1)[None, :, None]
        fill = cl * (1 - t) + cr * t
        top = np.zeros(w3, np.float32)
        bot = np.ones(w3, np.float32)
        for x in range(xs.min(), xs.max() + 1):
            col = np.nonzero(E[:, x])[0]
            if len(col):
                top[x], bot[x] = col[0], col[-1]
        v = np.clip((np.arange(h, dtype=np.float32)[:, None] - top[None]) / np.maximum(1, bot - top)[None], 0, 1)
        shade = (0.80 + 0.20 * np.clip(v / 0.45, 0, 1)) * (1 - 0.06 * np.clip((v - 0.75) / 0.25, 0, 1))
        fill = fill * shade[..., None]
        hole = E & ~keep
        a = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), max(0.8, r * 0.18))
        a = np.where(hole, np.maximum(a, 0.85), a) * cv2.dilate(E.astype(np.uint8), np.ones((5, 5), np.uint8))
        out = out * (1 - a[..., None]) + fill * a[..., None]
    res = sprite.copy()
    res[:, :w3] = out
    return res


def build(frames: Path, out: Path, grid: int, patch, gaze: bool, log=print) -> dict:
    """
    Make the body model for the export in `out` from the render cache `frames` (work/<name>/).
    Returns the "body" entry for manifest.json.
    """
    src = frames / "poster.png" if (frames / "poster.png").exists() else frames / "source.png"
    clean(out)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp = Path(tmp)
        meta = head3d.build(src, tmp, "body", max_side=MAX_SIDE, log=log)
        W, H = meta["width"], meta["height"]
        rgb = np.asarray(Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS))
        log("Maske für den bewegten Kopf …")
        person = np.asarray(Image.open(tmp / meta["person"]).convert("RGBA"))
        alpha = _union_alpha(person[..., 3].astype(np.float32) / 255, frames, grid, patch)
        Image.fromarray(np.dstack([rgb, np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)])).save(
            tmp / meta["person"], quality=90, method=5, exact=True)
        if meta.get("eye_tex"):
            f = tmp / meta["eye_tex"]["file"]
            sp = np.asarray(Image.open(f).convert("RGB")).astype(np.float32) / 255
            bx = meta["eye_tex"]["box"]
            x0, y0 = round(bx[0] * W), round(bx[1] * H)
            crop = rgb[y0:y0 + sp.shape[0], x0:x0 + sp.shape[1] // 3].astype(np.float32) / 255
            if crop.shape[:2] == (sp.shape[0], sp.shape[1] // 3):
                Image.fromarray(np.clip(_clean_white(sp, crop) * 255 + 0.5, 0, 255).astype(np.uint8)).save(f, optimize=True)
        names = {"person": "body-person.webp", "background": "body-bg.webp", "maps": "body-maps.png"}
        for k, n in names.items():
            shutil.move(tmp / meta[k], out / n)
            meta[k] = n
        if meta.get("eye_tex"):
            shutil.move(tmp / meta["eye_tex"]["file"], out / "body-eyes.png")
            meta["eye_tex"]["file"] = "body-eyes.png"
        for k in ("poster", "player", "made", "name"):
            meta.pop(k, None)
        meta["kind"] = "body"
        (out / "body.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    files = [f for f in FILES if (out / f).is_file()]
    return {"version": VERSION, "meta": "body.json", "patch": [round(float(v), 5) for v in patch],
            "gaze": bool(gaze and meta.get("eye_tex")), "files": files, "bytes": sum((out / f).stat().st_size for f in files)}
