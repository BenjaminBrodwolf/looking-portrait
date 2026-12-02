#!/usr/bin/env python3
"""
Checks that every frame looks the right way.

  python tools/check_direction.py work/<name>/

For each frame it measures (with MediaPipe) where the nose and the irises point,
relative to the center frame. A frame for "look right" must have the nose and the
irises moved to the right, a frame for "look down" must have them moved down.
Exit code 1 if a direction is wrong.
"""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lookingportrait.face import landmarks  # noqa: E402

# MediaPipe face mesh indices
NOSE_TIP = 1
EYE_A = (33, 133)    # outer, inner corner (viewer's left eye)
EYE_B = (362, 263)   # inner, outer corner (viewer's right eye)
IRIS_A, IRIS_B = 468, 473


def measure(img_rgb):
    p = landmarks(img_rgb)
    eye_a = (p[EYE_A[0]] + p[EYE_A[1]]) / 2
    eye_b = (p[EYE_B[0]] + p[EYE_B[1]]) / 2
    iod = np.linalg.norm(eye_b - eye_a)
    mid = (eye_a + eye_b) / 2
    nose = (p[NOSE_TIP] - mid) / iod
    iris = ((p[IRIS_A] - eye_a) + (p[IRIS_B] - eye_b)) / 2 / iod
    return nose, iris


def main():
    d = Path(sys.argv[1])
    files = sorted(d.glob("*_*.png"), key=lambda f: tuple(map(int, f.stem.split("_"))))
    n = int(round(len(files) ** 0.5))
    if n * n != len(files) or n < 2:
        sys.exit(f"expected a full n x n grid in {d}, found {len(files)} frames")
    m = {}
    for f in files:
        i, j = map(int, f.stem.split("_"))
        img = cv2.cvtColor(cv2.imread(str(f)), cv2.COLOR_BGR2RGB)
        m[i, j] = measure(img)
    c = (n - 1) // 2 if n % 2 else None
    ref_nose, ref_iris = m[c, c] if c is not None else (np.mean([v[0] for v in m.values()], 0), np.mean([v[1] for v in m.values()], 0))

    ok = True
    print("frame   look(x,y)    nose dx,dy     iris dx,dy")
    for (i, j), (nose, iris) in sorted(m.items()):
        lx, ly = j / (n - 1) * 2 - 1, i / (n - 1) * 2 - 1
        dn, di = nose - ref_nose, iris - ref_iris
        bad = []
        for axis, look in ((0, lx), (1, ly)):
            if abs(look) < 1e-6:
                continue
            if np.sign(dn[axis]) != np.sign(look):
                bad.append("nose-" + "xy"[axis])
            if np.sign(di[axis]) != np.sign(look) and abs(di[axis]) > 0.004:
                bad.append("iris-" + "xy"[axis])
        ok &= not bad
        print(f"{i}_{j}   {lx:+.2f},{ly:+.2f}   {dn[0]:+.3f},{dn[1]:+.3f}   {di[0]:+.3f},{di[1]:+.3f}   {'WRONG ' + ' '.join(bad) if bad else 'ok'}")
    print("\nall directions ok" if ok else "\nSOME DIRECTIONS ARE WRONG")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
