#!/usr/bin/env python3
"""Step 2 (standard, no ComfyUI): move the portrait like the chosen driver frames.

    python driver7x7/render_driver.py input/portrait.png --grid 3

Uses LivePortrait (MIT) directly through lookingportrait/render.py, the same code the main
generator uses. Face finding is MediaPipe only. No ComfyUI, no InsightFace, no landmark.onnx.

Motion transfer is "relative", like ComfyUI-LivePortraitKJ's "relative" mode:
    head rotation  = portrait rotation  * (driver frame rotation relative to the driver's neutral frame)
    expression     = portrait expression + (driver frame expression - driver neutral expression)
The expression part carries the eyeball direction (and small lid movements) of the driver.
Head position and size stay those of the portrait, so the framing and shoulders stay stable.
Then the repo's detail step moves the sharp photo pixels along (optical flow).

Writes full-size frames to <out>/lp_<grid>/x{X}_y{Y}.png
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lookingportrait.face import landmarks  # noqa: E402
from lookingportrait.render import Renderer, get_rotation_matrix  # noqa: E402


def load_rgb(path):
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        from PIL import Image
        return np.asarray(Image.open(path).convert("RGB"))
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


@torch.no_grad()
def driver_info(r, crop_rgb):
    I = r.w.prepare_source(crop_rgb)
    info = r.w.get_kp_info(I)
    return info, get_rotation_matrix(info["pitch"], info["yaw"], info["roll"])


EYE_KP = [11, 13, 15, 16]  # LivePortrait keypoints for eyeballs and lids


@torch.no_grad()
def drive(r, d_info, R_d, d0_info, R_d0, exp_gain=1.0, gains=None, exp_mode="full"):
    """gains: {axis: (gain for negative angles, gain for positive angles)}"""
    s = r.info
    R_rel = R_d @ R_d0.permute(0, 2, 1)
    if gains is not None:  # scale the relative rotation through its angles
        a = []
        for k in ("pitch", "yaw", "roll"):
            v = d_info[k] - d0_info[k]
            a.append(v * gains[k][int(float(v) > 0)])
        R_rel = get_rotation_matrix(a[0], a[1], a[2])
    R_new = R_rel @ r.R_s
    delta = d_info["exp"] - d0_info["exp"]
    if exp_mode == "eyes":  # take only the eyes from the clip: mouth, cheeks, brows stay the photo's
        keep = torch.zeros_like(delta)
        keep[:, EYE_KP] = 1
        delta = delta * keep
    elif exp_mode == "none":
        delta = delta * 0
    exp = s["exp"] + exp_gain * delta
    x_d = s["scale"] * (s["kp"] @ R_new + exp) + s["t"]
    out = r._decode(x_d)
    return r._limit(r._add_detail(out) if r.detail else out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("portrait")
    ap.add_argument("--grid", type=int, choices=(3, 7), default=7)
    ap.add_argument("--out", default=str(ROOT / "work" / "7x7"))
    ap.add_argument("--device", default="auto")
    ap.add_argument("--no-detail", action="store_true", help="skip the sharp-photo detail step")
    ap.add_argument("--max-yaw", type=float, default=18.0,
                    help="largest head turn left/right in degrees; LivePortrait squashes the face beyond ~20")
    ap.add_argument("--max-pitch", type=float, default=12.0, help="largest head nod up/down in degrees")
    ap.add_argument("--no-symmetric", dest="symmetric", action="store_false",
                    help="keep the driver's own range per side instead of stretching both sides to the limit")
    ap.add_argument("--region", default="", help="PNG mask, white = may move, black = stays the photo")
    ap.add_argument("--head", type=float, default=3.6,
                    help="size of the area the AI moves, relative to the face (as generate.py --head). "
                         "3.6 = whole head with hair and hat; 2.3 = face only (seams in the hair)")
    ap.add_argument("--only", default="", help="render only these cells, e.g. 0,3;6,6")
    ap.add_argument("--exp-mode", choices=("full", "eyes", "none"), default="full",
                    help="what to take from the clip's face: everything, only the eyes, or nothing (head only)")
    ap.add_argument("--dst", default="", help="output folder name (default lp_<grid>)")
    ap.add_argument("--exp-gain", type=float, default=1.0, help="strength of the driver's eye/face expression")
    args = ap.parse_args()

    out = Path(args.out)
    sel = json.loads((out / f"selection_{args.grid}.json").read_text())["selection"]
    ddir = out / f"driver_sel_{args.grid}"
    img = load_rgb(args.portrait)
    region = None
    if args.region:
        region = cv2.imread(args.region, cv2.IMREAD_GRAYSCALE)
        if region is None:
            raise SystemExit(f"Bereich nicht lesbar: {args.region}")
    r = Renderer(img, landmarks(img), device=args.device, detail=not args.no_detail, region=region,
                 crop_scale=args.head, crop_y=-0.125 - 0.12 * max(0.0, args.head - 2.3))  # same as generate.py
    infos = [driver_info(r, cv2.cvtColor(cv2.imread(str(ddir / s["file"])), cv2.COLOR_BGR2RGB)) for s in sel]
    d0, R0 = infos[0]  # neutral (3,3) comes first
    # One gain per axis and side for the whole grid: neighbours keep their order, both edges
    # reach the same limit (so left and right turn equally far), and never go past it.
    def side_gains(k, limit):
        v = [float(i[k] - d0[k]) for i, _ in infos]
        neg, pos = max([-x for x in v if x < 0] or [1e-3]), max([x for x in v if x > 0] or [1e-3])
        return (limit / neg, limit / pos) if args.symmetric else (min(1.0, limit / neg), min(1.0, limit / pos))
    gains = dict(yaw=side_gains("yaw", args.max_yaw), pitch=side_gains("pitch", args.max_pitch))
    gains["roll"] = (min(min(gains["yaw"]), min(gains["pitch"]), 1.0),) * 2
    print("head turn gains:", {k: tuple(round(g, 2) for g in v) for k, v in gains.items()})
    only = {tuple(map(int, c.split(","))) for c in args.only.split(";") if c}
    dst = out / (args.dst or f"lp_{args.grid}")
    dst.mkdir(exist_ok=True)
    t0 = time.time()
    todo = [(s, i) for s, i in zip(sel, infos) if not only or (s["x"], s["y"]) in only]
    for k, (s, (di, Rd)) in enumerate(todo):
        frame = drive(r, di, Rd, d0, R0, exp_gain=args.exp_gain, gains=gains, exp_mode=args.exp_mode)
        cv2.imwrite(str(dst / f"x{s['x']}_y{s['y']}.png"), cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
        print(f"progress {k + 1}/{len(todo)}", flush=True)
        print(f"({s['x']},{s['y']}) driver yaw {float(di['yaw']-d0['yaw']):+.1f}  pitch {float(di['pitch']-d0['pitch']):+.1f}")
    print(f"{len(sel)} Bilder in {time.time() - t0:.0f} s → {dst}")


if __name__ == "__main__":
    main()
