"""Face detection with MediaPipe (Apache-2.0). No InsightFace, so it is OK for commercial use."""
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

from .paths import FACE_MODEL

# MediaPipe face mesh indices (478-point model with irises)
IRIS_A, IRIS_B, NOSE_TIP, MOUTH_A, MOUTH_B = 468, 473, 1, 61, 291


class NoFaceError(RuntimeError):
    pass


def landmarks(img_rgb: np.ndarray) -> np.ndarray:
    """Return all face landmarks (N x 2, pixel coordinates) of the largest face."""
    if not FACE_MODEL.exists():
        raise FileNotFoundError(f"{FACE_MODEL} fehlt. Zuerst ./setup.sh ausführen.")
    opts = FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(FACE_MODEL)),
        running_mode=RunningMode.IMAGE,
        num_faces=4,
    )
    with FaceLandmarker.create_from_options(opts) as det:
        res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(img_rgb)))
    if not res.face_landmarks:
        raise NoFaceError("Kein Gesicht gefunden. Nimm ein Foto mit einem gut sichtbaren Gesicht von vorne.")
    h, w = img_rgb.shape[:2]
    faces = [np.array([[p.x * w, p.y * h] for p in f], dtype=np.float32) for f in res.face_landmarks]
    return max(faces, key=lambda f: np.ptp(f[:, 0]) * np.ptp(f[:, 1]))


def five_points(lmk: np.ndarray) -> np.ndarray:
    """5 points in the order LivePortrait's crop expects: eye, eye, nose, mouth, mouth."""
    return lmk[[IRIS_A, IRIS_B, NOSE_TIP, MOUTH_A, MOUTH_B]]


# eyelid top, bottom and the two corners for each eye (MediaPipe face mesh)
EYE_LIDS = ((159, 145, 33, 133), (386, 374, 362, 263))


def eye_open_ratio(lmk: np.ndarray) -> np.ndarray:
    """Eye height / eye width for both eyes, shape (1, 2). Same kind of number LivePortrait uses."""
    r = [np.linalg.norm(lmk[t] - lmk[b]) / (np.linalg.norm(lmk[a] - lmk[c]) + 1e-6) for t, b, a, c in EYE_LIDS]
    return np.array([r], dtype=np.float32)
