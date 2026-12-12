#!/usr/bin/env python3
"""Video mode: the portrait plays a reference video (head pose, eyes, mimic), like the LivePortrait demos.

    python driver7x7/animate.py --prepare clip.mp4 --out work/v --seconds 10 --fps 25     # 1. video -> face crops
    python driver7x7/animate.py input/portrait.png --out work/v                             # 2. crops -> frames

Step 1 runs on the CPU (MediaPipe only). It writes small face crops, so a rented GPU needs only
these and the photo for step 2, never the video.
Step 2 uses LivePortrait (MIT) through lookingportrait/render.py. No ComfyUI, no InsightFace.

Motion transfer is "relative" to the first frame of the clip:
    head rotation = portrait rotation * (clip frame rotation relative to the clip's first frame)
    expression    = portrait expression + (clip frame expression - first frame expression)
So start the clip with a calm face looking into the camera. Head position and size stay those
of the portrait. The motion is smoothed a little over time, so the head does not tremble.

Writes <out>/vcrops/00001.jpg … + meta.json (step 1) and <out>/<dst>/f_00001.jpg … (step 2).
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def smooth_time(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur along the first axis (time). The ends are held, not pulled to zero."""
    if sigma <= 0.05 or len(a) < 3:
        return a
    r = max(1, int(round(3 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    flat = a.reshape(len(a), -1).astype(np.float64)
    pad = np.concatenate([np.repeat(flat[:1], r, 0), flat, np.repeat(flat[-1:], r, 0)])
    out = np.stack([np.convolve(pad[:, j], k, mode="valid") for j in range(pad.shape[1])], 1)
    return out.reshape(a.shape).astype(a.dtype)


def blur_time(a: np.ndarray, sigma: float) -> np.ndarray:
    """Like smooth_time for large arrays (a motion field per frame): Gaussian blur over time, the ends held."""
    if sigma <= 0.05 or len(a) < 3:
        return a
    r = max(1, int(round(3 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    n = len(a)
    out = np.zeros(a.shape, np.float32)
    for j, w in zip(range(-r, r + 1), k):
        out += w * a[np.clip(np.arange(n) + j, 0, n - 1)]
    return out.astype(a.dtype)


def prepare(video, out: Path, start: float, seconds: float, fps: float):
    """Pick frames at the wanted rate, find the face (MediaPipe), cut steady 256 px crops."""
    from analyse_driver import detector, detect
    cap = cv2.VideoCapture(str(video))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    fps = min(fps, src_fps)
    want = max(1, int(round(seconds * fps)))
    picks = sorted({int(round((start + k / fps) * src_fps)) for k in range(want)})
    picks = [i for i in picks if i < total] or [0]
    last = picks[-1]
    pset = set(picks)

    boxes = {}
    with detector(video=True) as det:
        i = 0
        while i <= last:
            if not cap.grab():
                break
            if i in pset:
                ok, bgr = cap.retrieve()
                if not ok:
                    break
                lmk, _ = detect(det, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), int(i * 1000 / src_fps))
                if lmk is not None:
                    c = (lmk.min(0) + lmk.max(0)) / 2
                    boxes[i] = (c[0], c[1], max(np.ptp(lmk[:, 0]), np.ptp(lmk[:, 1])))
                if len(boxes) % 25 == 0:
                    print(f"progress {picks.index(i)}/{2 * len(picks)}", flush=True)
            i += 1
    cap.release()
    if len(boxes) < max(3, len(picks) // 4):
        raise SystemExit("Im Video ist kaum ein Gesicht zu finden. Bitte ein Video mit gut sichtbarem Gesicht von vorne nehmen.")
    # frames without a face: keep the box of the nearest frame that has one
    have = sorted(boxes)
    arr = np.array([boxes[min(have, key=lambda h: abs(h - i))] for i in picks], np.float32)
    arr = smooth_time(arr, 0.2 * fps)  # a steady crop: the camera view of the face does not jitter
    arr[:, 2] = np.median(arr[:, 2])   # one size for the whole clip

    crops = out / "vcrops"
    shutil.rmtree(crops, ignore_errors=True)
    crops.mkdir(parents=True)
    cap = cv2.VideoCapture(str(video))
    i = k = 0
    size, scale, vy = 256, 2.2, -0.1
    while i <= last:
        if not cap.grab():
            break
        if i in pset:
            ok, bgr = cap.retrieve()
            if not ok:
                break
            cx, cy, s = arr[k]
            s *= scale
            cy += vy * s
            M = np.array([[size / s, 0, size / 2 - cx * size / s], [0, size / s, size / 2 - cy * size / s]], np.float32)
            crop = cv2.warpAffine(bgr, M, (size, size), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
            k += 1
            cv2.imwrite(str(crops / f"{k:05d}.jpg"), crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if k % 25 == 0:
                print(f"progress {len(picks) + k}/{2 * len(picks)}", flush=True)
        i += 1
    cap.release()
    meta = {"fps": fps, "n": k, "start": picks[0] / src_fps, "seconds": k / fps, "found": len(boxes)}
    (out / "meta.json").write_text(json.dumps(meta))
    print(f"{k} Bilder aus dem Video ({k / fps:.1f} s bei {fps:.0f} Bildern/s), Gesicht in {len(boxes)} gefunden.", flush=True)


def render(a):
    import torch
    from lookingportrait.face import landmarks
    from lookingportrait.render import Renderer, get_rotation_matrix
    from render_driver import load_rgb, driver_info, EYE_KP

    out = Path(a.out)
    files = sorted((out / "vcrops").glob("*.jpg"))
    if not files:
        raise SystemExit("Keine Video-Bilder gefunden. Zuerst --prepare ausführen.")
    img = load_rgb(a.portrait)
    H, W = img.shape[:2]
    if max(H, W) > a.max_side:  # a video does not need the full photo size; smaller is much faster
        f = a.max_side / max(H, W)
        img = cv2.resize(img, (int(W * f) // 2 * 2, int(H * f) // 2 * 2), interpolation=cv2.INTER_AREA)
    else:
        img = np.ascontiguousarray(img[:H // 2 * 2, :W // 2 * 2])  # even size for the video codec
    region = None
    if a.region:
        region = cv2.imread(a.region, cv2.IMREAD_GRAYSCALE)
        if region is None:
            raise SystemExit(f"Bereich nicht lesbar: {a.region}")
    # crop_y: where the moved square sits. The mouse editor pushes it far up for hats and hair
    # (-0.125 - 0.12 * (head - 2.3)); with head 3.6 its lower edge then cuts through the mouth, so
    # mouth and chin stayed still below a line. A video needs the whole face incl. chin inside.
    r = Renderer(img, landmarks(img), device=a.device, detail=not a.no_detail, region=region,
                 crop_scale=a.head, crop_y=a.crop_y, region_motion=True, eye_mode=a.eyes)
    r.lid_motion = True  # blink and wink of the clip: the lid closes over the pupil
    n = len(files)
    with torch.no_grad():
        ang, exp = [], []
        for k, f in enumerate(files, 1):
            info, _ = driver_info(r, cv2.cvtColor(cv2.imread(str(f)), cv2.COLOR_BGR2RGB))
            ang.append([float(info[key]) for key in ("pitch", "yaw", "roll")])
            exp.append(info["exp"][0].float().cpu().numpy())
            if k % 25 == 0:
                print(f"progress {k}/{11 * n}", flush=True)
    fps = json.loads((out / "meta.json").read_text())["fps"]
    sig = a.smooth * fps / 25
    # The AI reads pose and face from each video picture by itself, so both tremble a little from picture
    # to picture. On a sharp photo that shows as a flicker of the whole face. The head is slow: smooth it
    # most. Lips less. Lids are fast (blink, wink): smooth them least.
    ang = smooth_time(np.array(ang, np.float32), sig * a.calm * 2.2)
    exp = np.array(exp, np.float32)
    lids = smooth_time(exp[:, EYE_KP], sig * 0.7)
    exp = smooth_time(exp, sig * a.calm * 1.5)
    exp[:, EYE_KP] = lids
    ang -= ang[0]
    exp -= exp[0]
    # never turn further than the limits: one gain per axis and side for the whole clip
    for j, lim in ((0, a.max_pitch), (1, a.max_yaw), (2, a.max_yaw)):
        for sign in (-1, 1):
            m = ang[:, j] * sign > 0
            top = float((ang[:, j] * sign).max())
            if top > lim:
                ang[m, j] *= lim / top
    if a.exp_mode == "eyes":
        keep = np.zeros_like(exp)
        keep[:, EYE_KP] = 1
        exp *= keep
    elif a.exp_mode == "none":
        exp *= 0
    if a.back > 0:  # end like it began: the last part glides back to the photo's own pose and face
        k = min(n - 1, max(2, round(a.back * fps)))
        w = np.linspace(1, 0, k, dtype=np.float32)
        w = w * w * (3 - 2 * w)  # soft start and soft stop
        ang[-k:] *= w[:, None]
        exp[-k:] *= w.reshape(-1, *([1] * (exp.ndim - 1)))
    if a.first or a.count:
        ang, exp = ang[a.first:a.first + (a.count or n)], exp[a.first:a.first + (a.count or n)]
        n = len(ang)
    print(f"Kopf im Video: seitlich bis {np.abs(ang[:, 1]).max():.0f}°, nicken bis {np.abs(ang[:, 0]).max():.0f}°", flush=True)

    dst = out / (a.dst or "vframes")
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    s = r.info
    dev, dt = s["exp"].device, s["exp"].dtype
    t0 = time.time()

    def decode(k):
        p, y, ro = (torch.tensor([float(v)], device=dev) for v in ang[k])
        R_new = get_rotation_matrix(p, y, ro).to(dt) @ r.R_s
        e = s["exp"] + a.exp_gain * torch.tensor(exp[k], device=dev, dtype=dt)[None]
        return r._decode(s["scale"] * (s["kp"] @ R_new + e) + s["t"])

    with torch.no_grad():
        # The sharp photo is laid on each frame along a motion field (Renderer.detail_flow). Made frame by
        # frame, that field trembles a little: skin and knit shimmer, the face seems to flicker. So first
        # the fields of all frames, then a blur over time, then the frames.
        flows, kept = None, []
        if r.detail and a.flow_smooth > 0 and n > 2:
            for k in range(n):
                o = decode(k)
                f = r.detail_flow()
                if flows is None:
                    flows = np.zeros((n, *f.shape), np.float16)
                flows[k] = f
                kept.append((o, r._crop_out))  # the AI's picture: made once, used again below
                if k % 5 == 4:
                    print(f"progress {n + 7 * (k + 1)}/{11 * n}", flush=True)
            flows = blur_time(flows, a.flow_smooth * fps / 25)
        base = 8 if flows is not None else 1
        for k in range(n):
            if flows is None:
                o = decode(k)
                o = r._add_detail(o) if r.detail else o
            else:
                o, r._crop_out = kept[k]
                kept[k] = None
                o = r._add_detail(o, flows[k].astype(np.float32))
            o = r._limit(o)
            cv2.imwrite(str(dst / f"f_{k + 1:05d}.jpg"), cv2.cvtColor(o, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 93])
            print(f"progress {base * n + (11 - base) * (k + 1)}/{11 * n}", flush=True)
    print(f"{n} Bilder in {time.time() - t0:.0f} s → {dst}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("portrait", nargs="?")
    ap.add_argument("--prepare", metavar="VIDEO", help="step 1: cut face crops from this video")
    ap.add_argument("--out", required=True, help="work folder")
    ap.add_argument("--start", type=float, default=0.0, help="--prepare: start in the video, seconds")
    ap.add_argument("--seconds", type=float, default=10.0, help="--prepare: length to use")
    ap.add_argument("--fps", type=float, default=25.0, help="--prepare: pictures per second (never more than the video has)")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--no-detail", action="store_true", help="skip the sharp-photo detail step (about 3x faster, softer)")
    ap.add_argument("--head", type=float, default=3.6, help="size of the area the AI moves (3.6 = whole head with hair)")
    ap.add_argument("--crop-y", type=float, default=-0.125,
                    help="shift of the moved area: smaller = higher. -0.125 keeps mouth and chin inside")
    ap.add_argument("--region", default="", help="PNG mask, white = may move, black = stays the photo")
    ap.add_argument("--exp-mode", choices=("full", "eyes", "none"), default="full",
                    help="full = mimic of the whole face; eyes = only eyes and lids; none = head pose only")
    ap.add_argument("--exp-gain", type=float, default=1.0)
    ap.add_argument("--back", type=float, default=0,
                    help="seconds at the end in which head and face go back to the photo (0 = off). The video then ends "
                         "like it begins: it can loop, and the portrait on a web page can take over without a jump")
    ap.add_argument("--max-yaw", type=float, default=22.0, help="largest head turn (and tilt) in degrees")
    ap.add_argument("--max-pitch", type=float, default=15.0, help="largest nod in degrees")
    ap.add_argument("--smooth", type=float, default=1.0, help="smoothing over time in frames at 25/s, 0 = off")
    ap.add_argument("--calm", type=float, default=1.0, help="test: factor on the smoothing of head and lips")
    ap.add_argument("--eyes", choices=("photo", "model"), default="model",
                    help="photo = the photo's sharp iris is moved; model = the AI's own eye (softer, steadier)")
    ap.add_argument("--flow-smooth", type=float, default=1.2,
                    help="smoothing over time of the sharp-detail motion in frames at 25/s (stops the shimmer), 0 = off")
    ap.add_argument("--first", type=int, default=0, help="test: render only frames from this one on (0-based)")
    ap.add_argument("--count", type=int, default=0, help="test: render only this many frames (0 = all)")
    ap.add_argument("--max-side", type=int, default=1280, help="scale the photo down to this longest side")
    ap.add_argument("--dst", default="", help="output folder name (default vframes)")
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    if a.prepare:
        prepare(a.prepare, Path(a.out), a.start, a.seconds, a.fps)
    else:
        if not a.portrait:
            ap.error("portrait is missing")
        render(a)


if __name__ == "__main__":
    main()
