#!/usr/bin/env python3
"""
Checks that every frame looks the right way.

  python tools/check_direction.py work/<name>/

For each frame it measures (with MediaPipe) where the nose and the irises point,
A frame for "look right" must have the nose and the irises further right than the
frame in the middle column of the same row; a frame for "look down" must have them
lower than the frame in the middle row of the same column. (Comparing inside a row or
column keeps a tilted head from mixing up the axes.) Tiny moves are ignored.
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
    files = sorted((f for f in d.glob("*_*.png") if f.stem.replace("_", "").isdigit()), key=lambda f: tuple(map(int, f.stem.split("_"))))
    n = int(round(len(files) ** 0.5))
    if n * n != len(files) or n < 2:
        sys.exit(f"expected a full n x n grid in {d}, found {len(files)} frames")
    m = {}
    for f in files:
        i, j = map(int, f.stem.split("_"))
        img = cv2.cvtColor(cv2.imread(str(f)), cv2.COLOR_BGR2RGB)
        m[i, j] = measure(img)
    if n % 2 == 0:
        sys.exit("needs an odd grid (a middle row and column)")
    c = (n - 1) // 2
    ok = True
    print("frame   look(x,y)    nose dx,dy     iris dx,dy")
    for (i, j), (nose, iris) in sorted(m.items()):
        lx, ly = j / (n - 1) * 2 - 1, i / (n - 1) * 2 - 1
        dx_n, dx_i = nose[0] - m[i, c][0][0], iris[0] - m[i, c][1][0]   # same row, middle column
        dy_n, dy_i = nose[1] - m[c, j][0][1], iris[1] - m[c, j][1][1]   # same column, middle row
        bad = []
        for axis, look, dn, di in ((0, lx, dx_n, dx_i), (1, ly, dy_n, dy_i)):
            if abs(look) < 1e-6:
                continue
            if np.sign(dn) != np.sign(look) and abs(dn) > 0.01:
                bad.append("nose-" + "xy"[axis])
            if np.sign(di) != np.sign(look) and abs(di) > 0.01:
                bad.append("iris-" + "xy"[axis])
        ok &= not bad
        print(f"{i}_{j}   {lx:+.2f},{ly:+.2f}   {dx_n:+.3f},{dy_n:+.3f}   {dx_i:+.3f},{dy_i:+.3f}   {'WRONG ' + ' '.join(bad) if bad else 'ok'}")
    print("\nall directions ok" if ok else "\nSOME DIRECTIONS ARE WRONG")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
