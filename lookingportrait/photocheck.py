"""
Quick check of an uploaded photo, before the long render starts (light editor, web/einfach.html).

  check(image_bytes) -> {"checked": bool, "ok": bool, "problems": [...], "tips": [...], "face": [x, y, w, h] | None}

"problems" stop the upload (no face, photo cannot be read). "tips" are only hints (small face, head turned,
eyes closed, mouth open): the person can go on anyway. Without the face model (vendor/face_landmarker.task)
or mediapipe the answer is {"checked": False, "ok": True}: the render itself reports a missing face later.
"""
import numpy as np

MIN_FACE_PX = 160      # face width in pixels: below this the result gets soft
TURN_MAX = 0.22        # nose off the middle between the eyes, as a part of the eye distance
EYE_OPEN_MIN = 0.14    # eye height / width (same number as face.eye_open_ratio)
MOUTH_OPEN_MAX = 0.12  # gap between the lips / mouth width
MAX_SIDE = 1600        # the check runs on a smaller copy


def measure(lmk: np.ndarray) -> dict:
    """Numbers from the MediaPipe face mesh (N x 2 pixel points)."""
    from .face import IRIS_A, IRIS_B, MOUTH_A, MOUTH_B, NOSE_TIP, eye_open_ratio
    eye_d = float(np.linalg.norm(lmk[IRIS_A] - lmk[IRIS_B])) + 1e-6
    mid = (lmk[IRIS_A] + lmk[IRIS_B]) / 2
    x0, y0 = lmk.min(axis=0)
    x1, y1 = lmk.max(axis=0)
    mouth_w = float(np.linalg.norm(lmk[MOUTH_A] - lmk[MOUTH_B])) + 1e-6
    return {"face": [float(x0), float(y0), float(x1 - x0), float(y1 - y0)],
            "turn": float(abs(lmk[NOSE_TIP][0] - mid[0]) / eye_d),
            "eye_open": float(eye_open_ratio(lmk).min()),
            "mouth_open": float(np.linalg.norm(lmk[13] - lmk[14]) / mouth_w)}  # 13/14 = inner upper/lower lip


def judge(m: dict, scale: float = 1.0) -> list[str]:
    """Hints in plain German for the numbers of measure(). scale = original size / checked size."""
    tips = []
    if m["face"][2] * scale < MIN_FACE_PX:
        tips.append("Das Gesicht ist klein im Bild. Ein Foto, auf dem das Gesicht grösser ist, wird schärfer.")
    if m["turn"] > TURN_MAX:
        tips.append("Der Kopf ist zur Seite gedreht. Am besten schaut das Gesicht gerade in die Kamera.")
    if m["eye_open"] < EYE_OPEN_MIN:
        tips.append("Die Augen sind fast zu. Mit offenen Augen folgt der Blick der Maus besser.")
    if m["mouth_open"] > MOUTH_OPEN_MAX:
        tips.append("Der Mund ist offen. Mit geschlossenem Mund sieht das Lächeln echter aus.")
    return tips


def check(img_bytes: bytes) -> dict:
    try:
        import cv2
        from .face import FACE_MODEL, NoFaceError, landmarks
    except Exception:  # noqa: BLE001  (no mediapipe / opencv on this machine)
        return {"checked": False, "ok": True, "problems": [], "tips": [], "face": None}
    img = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return {"checked": True, "ok": False, "tips": [], "face": None,
                "problems": ["Das Foto lässt sich nicht öffnen. Bitte ein JPG, PNG oder WebP nehmen."]}
    if not FACE_MODEL.exists():
        return {"checked": False, "ok": True, "problems": [], "tips": [], "face": None}
    h, w = img.shape[:2]
    s = min(1.0, MAX_SIDE / max(h, w))
    small = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img
    try:
        lmk = landmarks(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    except NoFaceError:
        return {"checked": True, "ok": False, "tips": [], "face": None,
                "problems": ["Wir finden kein Gesicht auf dem Foto. Nimm ein Foto, auf dem man das Gesicht gut von vorne sieht."]}
    except Exception:  # noqa: BLE001  (the detector could not start: do not block the upload)
        return {"checked": False, "ok": True, "problems": [], "tips": [], "face": None}
    m = measure(lmk)
    fx, fy, fw, fh = m["face"]
    return {"checked": True, "ok": True, "problems": [], "tips": judge(m, 1 / s),
            "face": [fx / small.shape[1], fy / small.shape[0], fw / small.shape[1], fh / small.shape[0]]}
