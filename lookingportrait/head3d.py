"""
3D variant: one photo -> a 3D relief model of the person (real photo as texture).

No LivePortrait here. Tools, all OK for commercial use:
- Depth Anything V2 *Small* (Apache-2.0): how far away every pixel is. (Base/Large are CC-BY-NC: never use.)
- MediaPipe Face Landmarker (Apache-2.0): where the face is, and the true depth scale of the face.
- MODNet portrait matting (Apache-2.0): cuts the person out, with fine hair.
- OpenCV (Apache-2.0): fills the background behind the person.

Output in dist/<name>/ (kind "3d"): photo, depth map, person mask, turn weight, filled background,
head3d.json. The browser (web/looking-portrait-3d.js) builds the mesh from these and turns the head.
"""
import json
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .paths import FACE_MODEL, VENDOR

MATTE_MODEL = VENDOR / "modnet.onnx"       # MODNet portrait matting, Apache-2.0 (github.com/ZHKKKe/MODNet)
MATTE_URL = "https://huggingface.co/Xenova/modnet/resolve/main/onnx/model.onnx"
HF_CACHE = VENDOR / "hf"                   # the depth model is kept here (so a Docker image can hold it)
DEPTH_MODEL = "depth-anything/Depth-Anything-V2-Small-hf"  # Apache-2.0. NOT -Base / -Large (non-commercial).
VERSION = 3
DEPTH_GAIN = 1.4


def fetch_models(log=print):
    """Download what is missing (about 125 MB in total). setup.sh calls this, so a server has it all."""
    if not MATTE_MODEL.exists():
        import urllib.request
        log("Lade MODNet (25 MB) …")
        MATTE_MODEL.parent.mkdir(parents=True, exist_ok=True)
        tmp = MATTE_MODEL.with_suffix(".part")
        urllib.request.urlretrieve(MATTE_URL, tmp)
        tmp.rename(MATTE_MODEL)
    _load_depth()


def face_points(rgb: np.ndarray) -> np.ndarray:
    """478 face points (x, y in pixels, z in the same pixel scale, smaller z = nearer) of the largest face."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode
    from .face import NoFaceError
    h, w = rgb.shape[:2]
    best = None
    # a small face in a wide photo is found more reliably in a crop, so try the full photo first, then tiles
    opts = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(FACE_MODEL)),
                                 running_mode=RunningMode.IMAGE, num_faces=4)
    with FaceLandmarker.create_from_options(opts) as det:
        res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        for f in res.face_landmarks:
            p = np.array([[q.x * w, q.y * h, q.z * w] for q in f], dtype=np.float32)
            if best is None or np.ptp(p[:, 0]) > np.ptp(best[:, 0]):
                best = p
        if best is not None:  # second pass on a crop around the face: more exact points
            x0, y0 = best[:, :2].min(0); x1, y1 = best[:, :2].max(0)
            s = max(x1 - x0, y1 - y0) * 1.1
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            a, b = int(max(0, cx - s)), int(max(0, cy - s))
            c, d = int(min(w, cx + s)), int(min(h, cy + s))
            crop = np.ascontiguousarray(rgb[b:d, a:c])
            res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
            if res.face_landmarks:
                cw, ch = c - a, d - b
                best = np.array([[q.x * cw + a, q.y * ch + b, q.z * cw] for q in res.face_landmarks[0]], dtype=np.float32)
    if best is None:
        raise NoFaceError("Kein Gesicht gefunden. Nimm ein Foto mit einem gut sichtbaren Gesicht von vorne.")
    return best


def matte(rgb: np.ndarray) -> np.ndarray:
    """
    How much of each pixel is the person, 0 … 1, with fine hair (MODNet).
    Two looks: a small one finds the whole person safely (shoulders too), a big one finds the single hairs.
    """
    import onnxruntime as ort
    if not MATTE_MODEL.exists():
        fetch_models()
    net = ort.InferenceSession(str(MATTE_MODEL), providers=["CPUExecutionProvider"])
    h, w = rgb.shape[:2]

    def look(side):
        f = side / max(h, w)
        nw, nh = max(32, round(w * f / 32) * 32), max(32, round(h * f / 32) * 32)
        x = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA).astype(np.float32) / 127.5 - 1
        y = net.run(None, {net.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
        return cv2.resize(y, (w, h), interpolation=cv2.INTER_LINEAR)

    whole, fine = look(512), look(min(1280, max(h, w)))
    near = cv2.dilate((whole > 0.1).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=max(2, round(max(h, w) / 60)))
    near = cv2.GaussianBlur(near.astype(np.float32), (0, 0), max(h, w) / 200)
    return np.clip(np.maximum(whole, fine) * near, 0, 1).astype(np.float32)


_depth = None


def _load_depth():
    global _depth
    if _depth is None:
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
        def get(local):
            return (AutoImageProcessor.from_pretrained(DEPTH_MODEL, cache_dir=HF_CACHE, local_files_only=local),
                    AutoModelForDepthEstimation.from_pretrained(DEPTH_MODEL, cache_dir=HF_CACHE, local_files_only=local).eval())
        try:
            _depth = get(True)       # already downloaded (setup.sh): no network needed
        except OSError:
            _depth = get(False)
    return _depth


def disparity(rgb: np.ndarray, side: int = 770) -> np.ndarray:
    """Relative nearness per pixel (bigger = nearer), float32, same size as rgb."""
    import torch
    _load_depth()
    proc, model = _depth
    h, w = rgb.shape[:2]
    f = side / max(h, w)
    nh, nw = max(14, round(h * f / 14) * 14), max(14, round(w * f / 14) * 14)
    inp = proc(images=Image.fromarray(rgb), return_tensors="pt", do_resize=True,
               size={"height": nh, "width": nw}, keep_aspect_ratio=False)
    with torch.no_grad():
        d = model(**inp).predicted_depth[0].numpy()
    return cv2.resize(d, (w, h), interpolation=cv2.INTER_CUBIC).astype(np.float32)


def _guided(guide_rgb: np.ndarray, src: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Guided filter (He et al.): makes the edges of src follow the edges of the photo. Plain OpenCV."""
    g = cv2.cvtColor(guide_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    k = (2 * r + 1, 2 * r + 1)
    mean = lambda x: cv2.blur(x, k)
    mg, ms = mean(g), mean(src)
    a = (mean(g * src) - mg * ms) / (mean(g * g) - mg * mg + eps)
    b = ms - a * mg
    return mean(a) * g + mean(b)


def _fill(rgb: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """
    Fill the area behind the person from the colours around it ("push-pull"): shrink the picture
    step by step using only real background pixels, then grow it back into the hole. Gives a soft,
    calm fill with no streaks. Only a thin strip of it is ever seen, next to the turning head.
    """
    col = rgb.astype(np.float32) * valid[..., None]
    wgt = valid.astype(np.float32)
    levels = [(col, wgt)]
    while min(levels[-1][1].shape) > 2:
        c, w = levels[-1]
        size = (max(1, c.shape[1] // 2), max(1, c.shape[0] // 2))
        levels.append((cv2.resize(c, size, interpolation=cv2.INTER_AREA), cv2.resize(w, size, interpolation=cv2.INTER_AREA)))
    c, w = levels[-1]
    out = c / np.maximum(w, 1e-6)[..., None]
    for c, w in reversed(levels[:-1]):
        up = cv2.resize(out, (c.shape[1], c.shape[0]), interpolation=cv2.INTER_LINEAR)
        k = np.clip(w * 4, 0, 1)[..., None]          # trust real pixels, else take the coarser level
        out = (c / np.maximum(w, 1e-6)[..., None]) * k + up * (1 - k)
    return np.clip(out, 0, 255)


# MediaPipe face mesh: the edge of each eye opening (along the lids), in order around the eye
EYE_RING = ((33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246),
            (362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398))
IRIS = ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477)))


def _eye_sprites(rgb: np.ndarray, P: np.ndarray, path: Path) -> list:
    """
    What the browser needs to move ONLY the iris: the lids and the white of the eye stay where they are.
    One small PNG around both eyes, three pictures side by side:
      1. the eyes with the iris taken out (white of the eye filled in from the white around it)
      2. the whole round iris (the part hidden under the lid is filled in from the iris itself)
      3. masks: red = eye opening (cut along the lids), green = iris disc
    The browser draws, only inside the opening: picture 1, and on it the iris of picture 2 moved a little.
    Returns the place of the box in the photo: [x, y, width, height] as shares of the photo.
    """
    H, W = rgb.shape[:2]
    pts = np.concatenate([P[list(r), :2] for r in EYE_RING])
    pad = 0.35 * float(np.ptp(P[list(EYE_RING[0]), 0]))
    x0, y0 = np.floor(pts.min(0) - pad).astype(int); x1, y1 = np.ceil(pts.max(0) + pad).astype(int)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    crop = rgb[y0:y1, x0:x1].copy()
    h, w = crop.shape[:2]
    S = 4                                             # draw the masks 4 x bigger, then shrink: smooth edges
    opening = np.zeros((h * S, w * S), np.uint8)
    disc = np.zeros((h * S, w * S), np.uint8)
    wide = np.zeros((h * S, w * S), np.uint8)
    for ring, (c, rim) in zip(EYE_RING, IRIS):
        poly = ((P[list(ring), :2] - (x0, y0)) * S).astype(np.int32)
        cv2.fillPoly(opening, [poly], 255, lineType=cv2.LINE_AA)
        r = float(np.mean([np.linalg.norm(P[i, :2] - P[c, :2]) for i in rim]))
        ctr = tuple(int(round(v)) for v in (P[c, :2] - (x0, y0)) * S)
        cv2.circle(disc, ctr, int(round(r * 1.08 * S)), 255, -1, lineType=cv2.LINE_AA)
        cv2.circle(wide, ctr, int(round(r * 1.25 * S)), 255, -1, lineType=cv2.LINE_AA)
    eye_w = float(np.ptp(P[list(EYE_RING[0]), 0]))
    k = max(1, int(round(eye_w * S * 0.025)))         # pull the edge a little inside the lids: no lashes, no lid skin
    opening = cv2.erode(opening, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    small = lambda m, blur: cv2.GaussianBlur(cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255, (0, 0), blur)
    soft = max(0.6, eye_w * 0.02)
    m_open, m_disc, m_wide = small(opening, soft), small(disc, soft), small(wide, 0.01)
    hard_open = cv2.resize(opening, (w, h), interpolation=cv2.INTER_AREA) > 200
    # 1. white of the eye without iris: fill from the white only (inside the opening, away from the iris)
    white = _fill(crop, hard_open & (m_wide < 0.02))
    white = cv2.GaussianBlur(white, (0, 0), max(0.8, eye_w * 0.02))
    keep = (hard_open & (m_wide < 0.02)).astype(np.float32)[..., None]
    white = crop * keep + white * (1 - keep)
    # 2. the full iris: what the lid hides is continued from the visible iris
    iris = _fill(crop, hard_open & (m_disc > 0.6))
    vis = (hard_open & (m_disc > 0.6)).astype(np.float32)[..., None]
    iris = crop * vis + iris * (1 - vis)
    q = lambda x: np.clip(x * 255 + 0.5, 0, 255).astype(np.uint8)
    masks = np.dstack([q(m_open), q(m_disc), np.zeros((h, w), np.uint8)])
    Image.fromarray(np.hstack([np.clip(white, 0, 255).astype(np.uint8), np.clip(iris, 0, 255).astype(np.uint8), masks])).save(path, optimize=True)
    return [round(x0 / W, 6), round(y0 / H, 6), round(w / W, 6), round(h / H, 6)]


def build(photo: Path, out: Path, name: str, max_side: int = 1600, depth_px: int = 512, log=print, rim_back: float = 0.06) -> dict:
    """Make the 3D export for one photo. Returns the meta dict that is also saved as head3d.json."""
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(photo).convert("RGB")
    f = min(1.0, max_side / max(img.size))
    if f < 1:
        img = img.resize((round(img.width * f), round(img.height * f)), Image.LANCZOS)
    rgb = np.array(img)
    H, W = rgb.shape[:2]

    log("Gesicht suchen …")
    P = face_points(rgb)
    fx0, fy0 = P[:, :2].min(0); fx1, fy1 = P[:, :2].max(0)
    fw, fh = fx1 - fx0, fy1 - fy0
    cx, chin_y = float(P[:, 0].mean()), float(P[152, 1])

    log("Person vom Hintergrund trennen …")
    person = matte(rgb)
    # only the person the face belongs to: the connected area that holds the face
    n, lab = cv2.connectedComponents((person > 0.5).astype(np.uint8))
    keep = lab == lab[int(np.clip(P[1, 1], 0, H - 1)), int(np.clip(P[1, 0], 0, W - 1))]
    keep = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=max(2, round(0.12 * fw)))
    alpha = (person * cv2.GaussianBlur(keep.astype(np.float32), (0, 0), 2)).astype(np.float32)
    alpha = np.clip((alpha - 0.06) / 0.9, 0, 1)      # drop the faint haze the matting leaves around the head

    log("Tiefe schätzen (KI) …")
    disp = disparity(rgb)
    # A second, closer look at the head gives finer detail (nose, lips, hair). Fit it onto the full map.
    s = max(fw, fh) * 1.25
    a, b = int(max(0, cx - s)), int(max(0, (fy0 + fy1) / 2 - s))
    c, d = int(min(W, cx + s)), int(min(H, (fy0 + fy1) / 2 + s))
    if (c - a) < 0.8 * W or (d - b) < 0.8 * H:
        near = disparity(np.ascontiguousarray(rgb[b:d, a:c]))
        ref = disp[b:d, a:c]
        A = np.stack([near.ravel(), np.ones(near.size)], 1)
        k, o = np.linalg.lstsq(A, ref.ravel(), rcond=None)[0]
        near = near * k + o
        ph, pw = near.shape
        yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
        edge = np.minimum(np.minimum(xx, pw - 1 - xx) / (pw * 0.2), np.minimum(yy, ph - 1 - yy) / (ph * 0.2))
        wgt = np.clip(edge, 0, 1); wgt = wgt * wgt * (3 - 2 * wgt)
        disp[b:d, a:c] = ref * (1 - wgt) + near * wgt

    # True scale: MediaPipe knows how deep a face is (nose to cheek) in pixels. Fit the AI depth to it.
    ix = np.clip(P[:, 0].round().astype(int), 0, W - 1); iy = np.clip(P[:, 1].round().astype(int), 0, H - 1)
    dv, zv = disp[iy, ix], -P[:, 2]          # zv: bigger = nearer, pixels
    A = np.stack([dv, np.ones_like(dv)], 1)
    k, o = np.linalg.lstsq(A, zv, rcond=None)[0]
    if not np.isfinite(k) or k <= 0:
        k = 0.35 * fw / (np.ptp(dv) + 1e-6)
    # MediaPipe's own depth is a bit flat. Checked by turning the model and measuring the angle again: x 1.4 fits.
    z = disp * k * DEPTH_GAIN                 # nearness in photo pixels (offset does not matter)

    # Under the jaw the depth drops fast (jaw in front, neck behind). A turning head would pull that step
    # apart like a rubber skin. So the neck is brought forward to the jaw; lower down the head turn fades
    # out anyway. The neck then bends with the head in one soft piece.
    JAW = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361, 323, 454]
    jx, jy = P[JAW, 0], P[JAW, 1]
    order = np.argsort(jx)
    xs_ = np.concatenate([[jx.min() - 0.5 * fw], jx[order], [jx.max() + 0.5 * fw]])
    ys_ = np.concatenate([[chin_y], jy[order], [chin_y]])            # beside the head: slowly down to chin height
    jaw_y = cv2.GaussianBlur(np.interp(np.arange(W), xs_, ys_).astype(np.float32)[None, :], (0, 0), 0.03 * fw)[0]
    low = [172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397]
    z_jaw = float(np.median(z[iy[low], ix[low]])) - 0.04 * fw
    yy0 = np.arange(H, dtype=np.float32)[:, None]
    under = np.clip((yy0 - jaw_y[None, :]) / (0.06 * fh), 0, 1)
    fade = 1 - np.clip((yy0 - chin_y) / (0.6 * fh), 0, 1)        # back to the true depth at the shoulders
    z = z + np.maximum(z_jaw - z, 0) * under * fade

    # Person depth only. Outside the person, continue the depth of the nearest person pixel, so the
    # mesh edge does not fall back to the wall (that would give long smeared triangles).
    solid = alpha > 0.6
    solid = cv2.erode(solid.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    _, idx = cv2.distanceTransformWithLabels((~solid).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    ys, xs = np.nonzero(solid)
    lut = np.zeros(idx.max() + 1, np.float32)
    lut[idx[ys, xs]] = z[ys, xs]
    zf = lut[idx]
    # round the edge off to the back, like a real head curves away
    dist = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 5)
    rim = np.clip(dist / (0.12 * fw), 0, 1)
    zf = zf - (1 - np.sqrt(1 - (1 - rim) ** 2)) * rim_back * fw * solid
    zf = cv2.GaussianBlur(zf, (0, 0), max(1.0, max(H, W) / 700))
    z_nose = float(zf[iy[1], ix[1]])
    z_lo, z_hi = float(np.percentile(zf[solid], 0.5)), float(zf[solid].max())
    z_lo = max(z_lo, z_nose - 1.6 * fw)       # never deeper than a head is
    depth = np.clip((zf - z_lo) / (z_hi - z_lo + 1e-6), 0, 1)

    # How much each pixel turns with the head: 1 = head, 0 = shoulders. Soft in between (neck bends).
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = np.clip((yy - (chin_y - 0.05 * fh)) / (0.55 * fh), 0, 1)
    wy = 1 - t * t * (3 - 2 * t)
    # only this head: other people beside it (group photo) stay still
    tx = np.clip((np.abs(xx - cx) - 1.3 * fw) / (0.9 * fw), 0, 1)
    weight = wy * (1 - tx * tx * (3 - 2 * tx))
    weight = cv2.GaussianBlur(weight.astype(np.float32), (0, 0), 0.06 * fw)

    log("Hintergrund hinter der Person füllen …")
    hole = cv2.dilate((alpha > 0.0).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=3)
    fill = _fill(rgb, hole == 0)
    hm = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 1.5)[..., None]
    bg = (rgb * (1 - hm) + fill * hm).astype(np.uint8)

    # files
    q = lambda x: np.clip(x * 255 + 0.5, 0, 255).astype(np.uint8)
    df = depth_px / max(H, W)
    dw, dh = max(2, round(W * df)), max(2, round(H * df))
    small_maps = np.dstack([cv2.resize(q(m), (dw, dh), interpolation=cv2.INTER_AREA) for m in (depth, weight, np.clip(alpha * 2, 0, 1))])
    Image.fromarray(small_maps).save(out / f"{name}-maps.png", optimize=True)       # R depth, G turn weight, B coarse person
    Image.fromarray(np.dstack([rgb, q(alpha)])).save(out / f"{name}-person.webp", quality=90, method=5, exact=True)
    Image.fromarray(bg).save(out / f"{name}-bg.webp", quality=84, method=5)
    img.save(out / f"{name}-poster.webp", quality=84, method=5)

    eye = (P[468, :2] + P[473, :2]) / 2
    # the two eye openings, so the browser can slide the iris a little (eyes look to the pointer before the head does)
    eyes = []
    for iris, ring, c0, c1, top, bot in ((468, (469, 470, 471, 472), 33, 133, 159, 145), (473, (474, 475, 476, 477), 362, 263, 386, 374)):
        mid = (P[c0, :2] + P[c1, :2]) / 2
        v = P[c1, :2] - P[c0, :2]
        eyes.append({"x": round(float(mid[0]) / W, 5), "y": round(float(mid[1]) / H, 5),
                     "hw": round(float(np.linalg.norm(v)) / 2 / W, 5),
                     "hh": round(float(np.linalg.norm(P[top, :2] - P[bot, :2])) / 2 / W, 5),
                     "angle": round(float(np.arctan2(v[1], v[0])), 4),
                     "r": round(float(np.mean([np.linalg.norm(P[i, :2] - P[iris, :2]) for i in ring])) / W, 5)})
    eye_box = _eye_sprites(rgb, P, out / f"{name}-eyes.png")
    meta = {
        "kind": "3d", "version": VERSION, "name": name, "width": W, "height": H,
        "person": f"{name}-person.webp", "background": f"{name}-bg.webp", "maps": f"{name}-maps.png", "poster": f"{name}-poster.webp",
        "depth_range": round((z_hi - z_lo) / W, 5),            # depth 0..1 = this many photo widths
        "nose_depth": round((z_nose - z_lo) / (z_hi - z_lo + 1e-6), 4),
        "eyes": eyes,
        "eye_tex": {"file": f"{name}-eyes.png", "box": eye_box},
        "nose": {"x": round(float(P[1, 0]) / W, 4), "y": round(float(P[1, 1]) / H, 4)},
        "face": {"x": round(cx / W, 4), "y": round(float(eye[1]) / H, 4), "width": round(float(fw) / W, 4),
                 "chin": round(chin_y / H, 4), "top": round(float(fy0) / H, 4)},
        # the head turns around a point inside the neck: under the ears, behind the face
        "pivot": {"x": round(cx / W, 4), "y": round((chin_y - 0.12 * fh) / H, 4), "back": round(0.55 * float(fw) / W, 4)},
        "player": {"yaw": 20, "pitch": 12, "ease": 0.06, "parallax": 0.25, "depth": 1.0, "light": 0.5, "camera": 1.0, "perspective": 1.6, "eyes": 1.0},
        "made": {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seconds": round(time.time() - t0, 1),
                 "tools": ["Depth Anything V2 Small (Apache-2.0)", "MediaPipe Face Landmarker (Apache-2.0)",
                           "MODNet (Apache-2.0)", "OpenCV (Apache-2.0)"]},
    }
    meta = json.loads(json.dumps(meta, default=float))      # plain numbers only
    (out / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log(f"Fertig in {meta['made']['seconds']} s.")
    return meta


def head_pose(rgb: np.ndarray):
    """(yaw, pitch) of the head in degrees, in the player's sense: yaw + = nose to the right of the picture, pitch + = nose up. None = no face."""
    import math
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode
    opts = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(FACE_MODEL)), running_mode=RunningMode.IMAGE,
                                 num_faces=1, output_facial_transformation_matrixes=True)
    with FaceLandmarker.create_from_options(opts) as det:
        res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not res.face_landmarks:
        return None
    R = np.array(res.facial_transformation_matrixes[0])[:3, :3]
    return (math.degrees(math.atan2(-R[2, 0], math.hypot(R[2, 1], R[2, 2]))), -math.degrees(math.atan2(R[2, 1], R[2, 2])))


KEY_FIELDS = ("person", "background", "maps", "depth_range", "nose_depth", "face", "pivot", "nose", "eyes", "eye_tex")


def build_keys(videos, out: Path, name: str, step: float = 4.0, limit: float = 28.0, max_side: int = 1600, log=print) -> dict:
    """
    Variant with AI video frames as "keys": a short clip where the head turns (e.g. from Wan 2.2) gives real
    side views. Frames about every `step` degrees become their own small 3D models; the browser turns each
    only the few degrees to the next one and blends. So the sides are real, not stretched.
    videos: one or more clips that all start at the rest pose (the photo). The first frame of the first clip is the rest pose.
    """
    t0 = time.time()
    frames = []                                    # (yaw, pitch, clip, index, rgb)
    for ci, v in enumerate(videos):
        cap = cv2.VideoCapture(str(v))
        i = 0
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            pose = head_pose(rgb)
            if pose:
                frames.append((pose[0], pose[1], ci, i, rgb))
            i += 1
        cap.release()
        log(f"Clip {ci + 1}: {i} Bilder gelesen")
    if not frames:
        from .face import NoFaceError
        raise NoFaceError("Kein Gesicht im Video gefunden.")
    rest = frames[0]
    lo, hi = max(min(f[0] for f in frames), rest[0] - limit), min(max(f[0] for f in frames), rest[0] + limit)
    targets = [rest[0] + k * step for k in range(-int((rest[0] - lo) // step), int((hi - rest[0]) // step) + 1)]
    picked = {}
    for t in targets:
        f = rest if abs(t - rest[0]) < 1e-6 else min(frames, key=lambda f: (abs(f[0] - t), f[3]))
        if abs(f[0] - t) <= step * 0.45:
            picked[(f[2], f[3])] = f
    keys_f = sorted(picked.values(), key=lambda f: f[0])
    log(f"{len(keys_f)} Stütz-Bilder: " + ", ".join(f"{f[0]:+.0f}°" for f in keys_f))
    tmp = out / ".frames"
    tmp.mkdir(parents=True, exist_ok=True)
    keys, rest_i, rest_meta = [], 0, None
    for n, f in enumerate(keys_f):
        fp = tmp / f"{n:02d}.png"
        Image.fromarray(f[4]).save(fp)
        m = build(fp, out, f"{name}-k{n:02d}", max_side=max_side, log=lambda *_: None)
        (out / m["poster"]).unlink()
        keys.append({**{k: m[k] for k in KEY_FIELDS}, "yaw": round(f[0], 2), "pitch": round(f[1], 2)})
        if f is rest:
            rest_i, rest_meta = n, m
            Image.fromarray(f[4]).save(out / f"{name}-poster.webp", quality=84, method=5)
        log(f"  Stütz-Bild {n + 1}/{len(keys_f)} fertig")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    meta = {**rest_meta, "name": name, "poster": f"{name}-poster.webp", "keys": keys, "rest": rest_i}
    meta["player"] = {**meta["player"], "yaw": round(min(limit, max(rest[0] - lo, hi - rest[0])), 1), "pitch": 8}
    meta["made"] = {**meta["made"], "seconds": round(time.time() - t0, 1), "keys": len(keys),
                    "tools": meta["made"]["tools"] + ["Video frames as keys (e.g. Wan 2.2, Apache-2.0)"]}
    (out / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log(f"Fertig in {meta['made']['seconds']} s.")
    return meta
