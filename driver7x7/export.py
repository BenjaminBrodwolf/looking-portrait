#!/usr/bin/env python3
"""Step 3: cut, check and export the frames.

    python driver7x7/export.py work/7x7/lp_3 --grid 3 --out work/7x7/check9          # test sheet only
    python driver7x7/export.py work/7x7/lp_7 --grid 7 --out driver7x7/demo/assets    # demo assets

- Cuts the same portrait window out of every frame (chosen once from the neutral frame),
  so all 49 images are the same size and line up exactly.
- Saves frames/x{X}_y{Y}.webp and frames.json (x=0 left, x=6 right, y=0 up, y=6 down,
  seen by the visitor; neutral = (3,3)).
- Direction check with MediaPipe on the finished frames: does the head turn and do the pupils
  move the right way compared to (3,3)? Result in check.json and on the contact sheet
  (green frame = ok, orange = pupils not clearly right, red = head wrong).
- contact_sheet.jpg: labelled overview with the driver frame used for each cell.
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analyse_driver import detector, detect, measure  # noqa: E402


def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Helvetica.ttc",
              "C:/Windows/Fonts/arialbd.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def window(neutral_rgb, lmk, aspect):
    """Portrait window (x0, y0, w, h) around the face, full photo height if possible."""
    H, W = neutral_rgb.shape[:2]
    h = H
    w = min(W, int(round(h * aspect)))
    if w == W and W / aspect < H:
        h = int(round(W / aspect))
    cx = (lmk[:, 0].min() + lmk[:, 0].max()) / 2
    cy = (lmk[:, 1].min() + lmk[:, 1].max()) / 2
    x0 = int(np.clip(cx - w / 2, 0, W - w))
    y0 = int(np.clip(cy - h * 0.42, 0, H - h))
    return x0, y0, w, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames_dir", help="folder with x{X}_y{Y}.png (from render_driver.py or run_comfy.py)")
    ap.add_argument("--grid", type=int, choices=(3, 7), default=7)
    ap.add_argument("--out", required=True)
    ap.add_argument("--selection", help="selection_<grid>.json (default: next to frames_dir)")
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--aspect", type=float, default=0.75, help="width / height of the portrait window")
    ap.add_argument("--quality", type=int, default=82)
    ap.add_argument("--test-note", default="", help="mark the series as a test (shown in the demo)")
    ap.add_argument("--alt", default="Porträt, das der Maus mit Kopf und Augen folgt")
    args = ap.parse_args()

    src, out = Path(args.frames_dir), Path(args.out)
    sel_path = Path(args.selection) if args.selection else src.parent / f"selection_{args.grid}.json"
    sel = {(s["x"], s["y"]): s for s in json.loads(sel_path.read_text())["selection"]}
    drv_dir = sel_path.parent / f"driver_sel_{args.grid}"
    cells = sorted(sel, key=lambda c: (c[1], c[0]))
    imgs = {c: cv2.cvtColor(cv2.imread(str(src / f"x{c[0]}_y{c[1]}.png")), cv2.COLOR_BGR2RGB) for c in cells}

    with detector(video=False) as det:
        lmk_n, _ = detect(det, imgs[(3, 3)])
        x0, y0, w, h = window(imgs[(3, 3)], lmk_n, args.aspect)
        W = args.width
        H = int(round(W * h / w))
        fdir = out / "frames"
        fdir.mkdir(parents=True, exist_ok=True)
        for f in fdir.glob("*.webp"):
            f.unlink()
        small, meas = {}, {}
        for c in cells:
            crop = cv2.resize(imgs[c][y0:y0 + h, x0:x0 + w], (W, H), interpolation=cv2.INTER_AREA)
            small[c] = crop
            Image.fromarray(crop).save(fdir / f"x{c[0]}_y{c[1]}.webp", quality=args.quality, method=6)
            lmk, mat = detect(det, crop)
            meas[c] = measure(lmk, mat, cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)) if lmk is not None else None

    # direction check against the neutral frame
    n = meas[(3, 3)]
    check = []
    for c in cells:
        m = meas[c]
        dx, dy = c[0] - 3, c[1] - 3
        row = dict(x=c[0], y=c[1])
        if m is None:
            row.update(head="no face", eyes="no face", ok=False)
        else:
            # Compare left/right with the middle of the same row, up/down with the middle of the same
            # column: a strong side turn shifts the up/down measure a little (perspective).
            rx_, ry_ = meas.get((3, c[1])) or n, meas.get((c[0], 3)) or n
            hx, hy = m["yaw_px"] - rx_["yaw_px"], m["pitch_px"] - ry_["pitch_px"]
            ex, ey = m["gaze_x"] - rx_["gaze_x"], m["gaze_y"] - ry_["gaze_y"]
            # Edge cells (|d| = 3): the head must turn clearly the asked way on each asked axis,
            # and the pupils must not point the opposite way.
            # Inner cells: head + pupils together must not point the opposite way (small steps are
            # often made with the eyes only, like a real person does).
            def axis_ok(h, e, d, th):
                if not d:
                    return True, True
                if abs(d) == 3:
                    return np.sign(h) == np.sign(d) and abs(h) > th, np.sign(e) == np.sign(d) or abs(e) < 0.02
                c = h + e
                return np.sign(c) == np.sign(d) or abs(c) < 0.01, np.sign(e) == np.sign(d) or abs(e) < 0.03
            (hx_ok, ex_ok), (hy_ok, ey_ok) = axis_ok(hx, ex, dx, 0.01), axis_ok(hy, ey, dy, 0.005)
            head_ok, eyes_ok = hx_ok and hy_ok, ex_ok and ey_ok
            row.update(head=[round(hx, 3), round(hy, 3)], eyes=[round(ex, 3), round(ey, 3)],
                       head_ok=bool(head_ok), eyes_ok=bool(eyes_ok), ok=bool(head_ok and eyes_ok))
        check.append(row)
    (out / "check.json").write_text(json.dumps(check, indent=1))

    # The 9-image preview becomes a 3x3 grid (0,3,6 -> 0,1,2), so the same player can show it.
    q = 1 if args.grid == 7 else 3
    n_ = 7 if args.grid == 7 else 3
    frames = dict(version=1, cols=n_, rows=n_, neutral=[3 // q, 3 // q], width=W, height=H, alt=args.alt,
                  frames=[dict(x=c[0] // q, y=c[1] // q, file=f"frames/x{c[0]}_y{c[1]}.webp") for c in cells])
    if args.test_note:
        frames.update(test=True, note=args.test_note)
    (out / "frames.json").write_text(json.dumps(frames, indent=1, ensure_ascii=False))

    sheet(out / "contact_sheet.jpg", cells, small, check, sel, drv_dir, args)
    bad = [f"({r['x']},{r['y']})" for r in check if not r["ok"]]
    total = sum(f.stat().st_size for f in fdir.glob("*.webp"))
    print(f"{len(cells)} WebP {W}x{H}, zusammen {total / 1e6:.1f} MB → {out}")
    print("Richtung ok für alle" if not bad else "Richtung prüfen: " + ", ".join(bad))


def sheet(path, cells, small, check, sel, drv_dir, args):
    idx = sorted({c[0] for c in cells})
    n = len(idx)
    tw = 300 if n == 3 else 180
    th = int(tw * small[cells[0]].shape[0] / small[cells[0]].shape[1])
    pad, head = 8, 100
    S = Image.new("RGB", (n * (tw + pad) + pad + 60, n * (th + pad) + pad + head + 50), "white")
    d = ImageDraw.Draw(S)
    title = "7×7 Kontaktübersicht" if n == 7 else "Test: 9 Posen"
    if args.test_note:
        title += " – TEST mit KI-Testclip, nicht final"
    d.text((pad, 10), title, fill="black", font=font(22))
    d.text((pad, 40), "x=0 links … x=6 rechts, y=0 oben … y=6 unten (Sicht Besucher). \nRahmen: grün = Kopf+Augen richtig, "
                      "orange = Augen unklar, rot = Kopf falsch.\nKleines Bild = verwendeter Frame aus dem Clip.",
           fill="black", font=font(11))
    chk = {(r["x"], r["y"]): r for r in check}
    for c in cells:
        i, j = idx.index(c[0]), idx.index(c[1])
        X, Y = pad + 60 + i * (tw + pad), head + pad + j * (th + pad)
        r = chk[c]
        col = (40, 170, 60) if r["ok"] else ((240, 150, 0) if r.get("head_ok") else (220, 40, 40))
        d.rectangle((X - 4, Y - 4, X + tw + 3, Y + th + 3), fill=col)
        S.paste(Image.fromarray(small[c]).resize((tw, th), Image.LANCZOS), (X, Y))
        dr = drv_dir / sel[c]["file"]
        if dr.exists():
            k = tw // 4
            S.paste(Image.open(dr).convert("RGB").resize((k, k)), (X + tw - k - 3, Y + th - k - 3))
        d.rectangle((X, Y, X + 58, Y + 22), fill="white")
        d.text((X + 4, Y + 3), f"{c[0]},{c[1]}", fill="black", font=font(15))
    for i, v in enumerate(idx):
        d.text((pad + 60 + i * (tw + pad) + tw // 2 - 8, S.height - 40), f"x={v}", fill="black", font=font(14))
        d.text((pad, head + pad + i * (th + pad) + th // 2), f"y={v}", fill="black", font=font(14))
    S.save(path, quality=88)


if __name__ == "__main__":
    main()
