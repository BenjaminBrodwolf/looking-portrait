#!/usr/bin/env python3
"""Step 1: measure every frame of the driver clip and pick one sharp frame per grid position.

    python driver7x7/analyse_driver.py input/driver.mp4 --out work/7x7 --grid 3   # 9 test poses
    python driver7x7/analyse_driver.py input/driver.mp4 --out work/7x7 --grid 7   # all 49

What it does
- MediaPipe (Apache-2.0) finds the face in every frame. From it we measure where the person
  looks *in the image*: head turn (yaw/pitch from the face mesh) plus where the pupils sit
  between the eye corners. Because it is measured in the picture, a mirrored selfie video
  is no problem.
- The grid spans the measured range around the median ("looking at the centre"),
  limited by --max-yaw / --max-pitch, because LivePortrait squashes the face at big angles.
- Per grid cell it takes the frame whose direction fits best, and prefers frames that are
  sharp, still (not in the middle of a movement), with open eyes and a closed mouth.
- The chosen frames are cut out around the face (256x256, what LivePortrait expects) and
  saved in grid order, the neutral pose (3,3) first. ComfyUI's "relative" mode measures
  every pose relative to that first frame.
"""
import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

ROOT = Path(__file__).resolve().parent.parent
FACE_MODEL = ROOT / "vendor" / "face_landmarker.task"

# MediaPipe face mesh indices
EYES = ((468, 33, 133, 159, 145), (473, 362, 263, 386, 374))  # iris, corner (img-left), corner (img-right), lid top, lid bottom
NOSE, CHEEK_L, CHEEK_R, FOREHEAD, CHIN = 1, 234, 454, 10, 152
LIP_TOP, LIP_BOT, MOUTH_L, MOUTH_R = 13, 14, 61, 291


def euler_from_matrix(m):
    r = np.asarray(m)[:3, :3]
    pitch = math.degrees(math.atan2(-r[2, 1], r[2, 2]))
    yaw = math.degrees(math.asin(np.clip(r[2, 0], -1, 1)))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return yaw, pitch, roll


def measure(lmk, matrix, gray):
    fw = np.linalg.norm(lmk[CHEEK_R] - lmk[CHEEK_L])
    # head proxies in image space (sign reference): + = towards image right / down
    mid = (lmk[CHEEK_L] + lmk[CHEEK_R]) / 2
    yaw_px = (lmk[NOSE, 0] - mid[0]) / fw
    fh = np.linalg.norm(lmk[CHIN] - lmk[FOREHEAD])
    pitch_px = (lmk[NOSE, 1] - (lmk[FOREHEAD, 1] + lmk[CHIN, 1]) / 2) / fh
    yaw, pitch, roll = euler_from_matrix(matrix) if matrix is not None else (np.nan,) * 3
    gx, gy, opens = [], [], []
    for iris, a, b, top, bot in EYES:
        ab = lmk[b] - lmk[a]
        w = np.linalg.norm(ab)
        t = float(np.dot(lmk[iris] - lmk[a], ab) / (w * w))
        gx.append(t - 0.5)
        gy.append(float((lmk[iris, 1] - (lmk[a, 1] + lmk[b, 1]) / 2) / w))
        opens.append(float(np.linalg.norm(lmk[top] - lmk[bot]) / w))
    mouth = float(np.linalg.norm(lmk[LIP_TOP] - lmk[LIP_BOT]) / np.linalg.norm(lmk[MOUTH_R] - lmk[MOUTH_L]))
    x0, y0 = np.maximum(lmk.min(0).astype(int), 0)
    x1, y1 = lmk.max(0).astype(int)
    sharp = float(cv2.Laplacian(gray[y0:y1, x0:x1], cv2.CV_64F).var()) if x1 > x0 and y1 > y0 else 0.0
    return dict(yaw=yaw, pitch=pitch, roll=roll, yaw_px=float(yaw_px), pitch_px=float(pitch_px),
                gaze_x=float(np.mean(gx)), gaze_y=float(np.mean(gy)), eye_open=float(np.mean(opens)),
                mouth=mouth, sharp=sharp, face_w=float(fw))


def detector(video):
    opts = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(FACE_MODEL)),
                                 running_mode=RunningMode.VIDEO if video else RunningMode.IMAGE,
                                 num_faces=1, output_facial_transformation_matrixes=True)
    return FaceLandmarker.create_from_options(opts)


def detect(det, rgb, ts=None):
    img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
    res = det.detect_for_video(img, ts) if ts is not None else det.detect(img)
    if not res.face_landmarks:
        return None, None
    h, w = rgb.shape[:2]
    lmk = np.array([[p.x * w, p.y * h] for p in res.face_landmarks[0]], dtype=np.float32)
    mat = res.facial_transformation_matrixes[0] if res.facial_transformation_matrixes else None
    return lmk, mat


def look_direction(rows, gaze_deg=(110.0, 110.0)):
    """Combined head + eye direction in degrees, image space: +x = looks to image right, +y = down."""
    yaw = np.array([r["yaw"] for r in rows])
    pitch = np.array([r["pitch"] for r in rows])
    # align the matrix angles' sign with the image-space proxies (robust to conventions/mirroring)
    sx = np.sign(np.corrcoef(yaw, [r["yaw_px"] for r in rows])[0, 1]) or 1
    sy = np.sign(np.corrcoef(pitch, [r["pitch_px"] for r in rows])[0, 1]) or 1
    lx = sx * yaw + gaze_deg[0] * np.array([r["gaze_x"] for r in rows])
    ly = sy * pitch + gaze_deg[1] * np.array([r["gaze_y"] for r in rows])
    return lx, ly, sx, sy


def face_crop(rgb, lmk, scale=2.2, vy=-0.1, size=256):
    c = (lmk.min(0) + lmk.max(0)) / 2
    s = max(np.ptp(lmk[:, 0]), np.ptp(lmk[:, 1])) * scale
    c[1] += vy * s
    M = np.array([[size / s, 0, size / 2 - c[0] * size / s], [0, size / s, size / 2 - c[1] * size / s]], np.float32)
    return cv2.warpAffine(rgb, M, (size, size), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)


def measure_video(path, out, max_fps=30.0):
    """
    Measure every frame (at most max_fps per second). The result is cached in <out>/measure.npz,
    keyed by the video's size and time, so a second run with other settings starts at once.
    Prints "progress a/b" lines for the editor.
    """
    st = Path(path).stat()
    key = f"{st.st_size}-{int(st.st_mtime)}-{max_fps}"
    cache = Path(out) / "measure.npz"
    if cache.exists():
        z = np.load(cache, allow_pickle=False)
        if str(z["key"]) == key:
            rows = json.loads(str(z["rows"]))
            frames = list(zip(z["idx"].tolist(), z["lmk"]))
            print("progress 1/1 (Messung aus dem Cache)", flush=True)
            return rows, frames, float(z["fps"]), int(z["n"])
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    step = max(1, int(round(fps / max_fps)))
    frames, rows = [], []
    with detector(video=True) as det:
        i = 0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if i % step == 0:
                ok, bgr = cap.retrieve()
                if not ok:
                    break
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                lmk, mat = detect(det, rgb, int(i * 1000 / fps))
                if lmk is not None:
                    r = measure(lmk, mat, cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
                    r.update(frame=i, t=i / fps)
                    rows.append(r)
                    frames.append((i, lmk))
            if i % 100 == 0:
                print(f"progress {i}/{total}", flush=True)
            i += 1
    if rows:
        np.savez(cache, key=key, rows=json.dumps(rows), idx=np.array([f[0] for f in frames]),
                 lmk=np.array([f[1] for f in frames], np.float32), fps=fps, n=i)
    return rows, frames, fps, i


def grid_cells(n):
    idx = [0, 3, 6] if n == 3 else list(range(7))
    return [(x, y) for y in idx for x in idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("driver")
    ap.add_argument("--out", default=str(ROOT / "work" / "7x7"))
    ap.add_argument("--grid", type=int, choices=(3, 7), default=7)
    ap.add_argument("--max-yaw", type=float, default=24.0, help="max combined left/right angle (deg)")
    ap.add_argument("--max-pitch", type=float, default=16.0, help="max combined up/down angle (deg)")
    ap.add_argument("--max-fps", type=float, default=30.0, help="measure at most this many frames per second")
    ap.add_argument("--cache-dir", default="", help="where the per-video measurement is kept (default: --out)")
    ap.add_argument("--range-pct", type=float, default=3.0, help="percentile used as the measured edge")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache_dir) if args.cache_dir else out
    cache_dir.mkdir(parents=True, exist_ok=True)
    rows, frames, fps, i = measure_video(args.driver, cache_dir, args.max_fps)
    if len(rows) < 20:
        raise SystemExit(f"Nur {len(rows)} Frames mit Gesicht gefunden. Ist es der richtige Clip?")
    print(f"{i} frames, face in {len(rows)}")

    lx, ly, sx, sy = look_direction(rows)
    # motion = how far the direction moves to the neighbours (frames in a pause are best)
    lm = np.array([f[1] for f in frames])
    fw = np.array([r["face_w"] for r in rows])
    speed = np.zeros(len(rows))
    speed[1:-1] = (np.linalg.norm(lm[2:] - lm[:-2], axis=2).mean(1) / fw[1:-1]) / 2
    speed[0], speed[-1] = speed[1], speed[-2]
    sharp = np.array([r["sharp"] for r in rows])
    sharp_n = (sharp - np.percentile(sharp, 5)) / (np.ptp(sharp) + 1e-6)
    eye = np.array([r["eye_open"] for r in rows])
    mouth = np.array([r["mouth"] for r in rows])
    blink = eye < 0.65 * np.median(eye)
    mouth_open = mouth > np.median(mouth) + 0.15

    cx, cy = float(np.median(lx)), float(np.median(ly))
    p = args.range_pct
    rx = min(cx - np.percentile(lx, p), np.percentile(lx, 100 - p) - cx, args.max_yaw)
    ry = min(cy - np.percentile(ly, p), np.percentile(ly, 100 - p) - cy, args.max_pitch)
    print(f"centre ({cx:.1f}, {cy:.1f}) deg, half range x {rx:.1f} deg, y {ry:.1f} deg")

    sel = []
    for gx, gy in grid_cells(args.grid):
        tx, ty = cx + (gx - 3) / 3 * rx, cy + (gy - 3) / 3 * ry
        d = ((lx - tx) / (rx / 3)) ** 2 + ((ly - ty) / (ry / 3)) ** 2
        cost = d + 40 * speed + 0.3 * (1 - sharp_n) + 50 * blink + 5 * mouth_open
        k = int(np.argmin(cost))
        sel.append(dict(x=gx, y=gy, frame=rows[k]["frame"], t=round(rows[k]["t"], 3),
                        look=[round(float(lx[k]), 2), round(float(ly[k]), 2)], target=[round(float(tx), 2), round(float(ty), 2)],
                        miss_cells=round(float(math.sqrt(d[k])), 2), speed=round(float(speed[k]), 4),
                        sharp=round(float(sharp[k]), 1)))
    sel.sort(key=lambda s: (s["x"], s["y"]) != (3, 3))  # neutral first for ComfyUI "relative"

    # cut the chosen frames
    wanted = {s["frame"] for s in sel}
    cap = cv2.VideoCapture(args.driver)
    raw, i = {}, 0
    while wanted - raw.keys():
        ok, bgr = cap.read()
        if not ok:
            break
        if i in wanted:
            raw[i] = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        i += 1
    lmk_by_frame = dict(frames)
    ddir = out / f"driver_sel_{args.grid}"
    ddir.mkdir(exist_ok=True)
    for f in ddir.glob("*.png"):
        f.unlink()
    for n, s in enumerate(sel):
        crop = face_crop(raw[s["frame"]], lmk_by_frame[s["frame"]])
        s["file"] = f"{n:03d}_x{s['x']}_y{s['y']}.png"
        cv2.imwrite(str(ddir / s["file"]), cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))

    meta = dict(driver=str(args.driver), fps=fps, frames=i, grid=args.grid, centre=[cx, cy], half_range=[rx, ry],
                sign=[sx, sy], selection=sel)
    (out / f"selection_{args.grid}.json").write_text(json.dumps(meta, indent=1))
    (out / "analysis.json").write_text(json.dumps(dict(rows=rows, lx=lx.tolist(), ly=ly.tolist()), indent=0))
    pose_map(out / f"pose_map_{args.grid}.png", lx, ly, sel, cx, cy, rx, ry)
    for s in sel:
        print(f"({s['x']},{s['y']}) frame {s['frame']:4d}  look {s['look']}  target {s['target']}  miss {s['miss_cells']}")


def pose_map(path, lx, ly, sel, cx, cy, rx, ry, size=560):
    img = np.full((size, size, 3), 255, np.uint8)
    span = max(np.ptp(lx), np.ptp(ly), 2 * rx, 2 * ry) * 0.6
    to = lambda x, y: (int(size / 2 + (x - cx) / span * size / 2), int(size / 2 + (y - cy) / span * size / 2))
    cv2.rectangle(img, to(cx - rx, cy - ry), to(cx + rx, cy + ry), (200, 200, 200), 1)
    for x, y in zip(lx, ly):
        cv2.circle(img, to(x, y), 2, (180, 180, 180), -1)
    for s in sel:
        cv2.line(img, to(*s["target"]), to(*s["look"]), (0, 120, 255), 1)
        cv2.circle(img, to(*s["look"]), 5, (0, 90, 220), -1)
        cv2.putText(img, f"{s['x']}{s['y']}", to(*s["look"]), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 1)
    cv2.putText(img, "grau: alle Frames, blau: gewaehlt, Rahmen: Raster (Sicht Besucher)", (8, size - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    cv2.imwrite(str(path), img)


if __name__ == "__main__":
    main()
