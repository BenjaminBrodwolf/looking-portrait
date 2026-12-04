"""Two small ComfyUI nodes for the 7x7 pipeline.

1. "LP7x7 MediaPipe-only Cropper"
   ComfyUI-LivePortraitKJ's own "MediaPipe Cropper" still loads LivePortrait's
   landmark.onnx (or landmark_model.pth, a converted copy). That model is
   non-commercial. This cropper does the same crop with MediaPipe only and
   builds the few landmark points LivePortrait reads (eye and lip ratios) from
   the MediaPipe face mesh. No landmark.onnx, no InsightFace.

2. "LP7x7 Load Images From Dir"
   Loads all PNG/JPG/WebP files of a folder (sorted by name) as one batch.
   Used for the pre-cut 256x256 driver frames.
"""
import os
import sys

import numpy as np
import torch
from PIL import Image

# LivePortrait 203-point indices that KJ's code reads -> MediaPipe face mesh index.
# Image-left eye: corner 0, top 6, corner 12, bottom 18. Image-right eye: 24, 30, 36, 42.
# Lips: corners 48 / 66, inner top 90, inner bottom 102.
LP203_FROM_MP = {
    0: 33, 6: 159, 12: 133, 18: 145,
    24: 362, 30: 386, 36: 263, 42: 374,
    48: 61, 66: 291, 90: 13, 102: 14,
}


def _kj_module(suffix):
    """Find a module of the loaded ComfyUI-LivePortraitKJ package (its folder name can differ)."""
    import importlib
    for name in list(sys.modules):
        if name.endswith("liveportrait.utils.crop"):
            root = name[: -len("liveportrait.utils.crop")]
            return importlib.import_module(root + suffix)
    raise RuntimeError("ComfyUI-LivePortraitKJ is not loaded")


class MediaPipeOnlyCropper:
    def __init__(self):
        # MediaPipe Tasks directly (KJ's own media_pipe helper needs an old mediapipe version)
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode
        model = os.environ.get("LP7X7_FACE_MODEL", os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                                                 "..", "..", "vendor", "face_landmarker.task"))
        self.mp = mp
        self.det = FaceLandmarker.create_from_options(FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model), running_mode=RunningMode.IMAGE, num_faces=4))
        self.crop_image = _kj_module("liveportrait.utils.crop").crop_image

    def lmk_extractor(self, img_rgb):
        res = self.det.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(img_rgb)))
        # largest face first
        return sorted(res.face_landmarks, key=lambda f: -(max(p.x for p in f) - min(p.x for p in f)))

    def crop_single_image(self, img_rgb, dsize, scale, vy_ratio, vx_ratio, face_index, face_index_order, rotate):
        import cv2
        faces = self.lmk_extractor(img_rgb)
        if not faces:
            return {}, None
        h, w = img_rgb.shape[:2]
        pts = np.array([[p.x * w, p.y * h] for p in faces[min(face_index, len(faces) - 1)]], dtype=np.float32)
        ret, crop = self.crop_image(img_rgb, pts, dsize=dsize, scale=scale, vy_ratio=vy_ratio,
                                    vx_ratio=vx_ratio, rotate=rotate)
        crop256 = cv2.resize(crop, (256, 256), interpolation=cv2.INTER_AREA)
        ret["pt_crop_256x256"] = ret["pt_crop"] * 256 / dsize
        ret["input_image_size"] = img_rgb.shape[:2]
        # 203-point array, only the indices LivePortrait's ratio functions use are filled.
        # Ratios are scale-free, so the crop transform is applied for consistency only.
        lmk = np.zeros((203, 2), dtype=np.float32)
        M = ret["M_o2c"]
        for lp_i, mp_i in LP203_FROM_MP.items():
            x, y = pts[mp_i]
            lmk[lp_i] = (M[0, 0] * x + M[0, 1] * y + M[0, 2], M[1, 0] * x + M[1, 1] * y + M[1, 2])
        ret["lmk_crop"] = lmk
        return ret, crop256


class LP7x7MediaPipeOnlyCropper:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    RETURN_TYPES = ("LPCROPPER",)
    RETURN_NAMES = ("cropper",)
    FUNCTION = "load"
    CATEGORY = "LivePortrait"

    def load(self):
        return (MediaPipeOnlyCropper(),)


class LP7x7LoadImagesFromDir:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"directory": ("STRING", {"default": ""})}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "load"
    CATEGORY = "LivePortrait"

    def load(self, directory):
        files = sorted(f for f in os.listdir(directory) if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")))
        if not files:
            raise ValueError(f"no images in {directory}")
        imgs = [np.asarray(Image.open(os.path.join(directory, f)).convert("RGB"), dtype=np.float32) / 255 for f in files]
        return (torch.from_numpy(np.stack(imgs)),)


NODE_CLASS_MAPPINGS = {
    "LP7x7MediaPipeOnlyCropper": LP7x7MediaPipeOnlyCropper,
    "LP7x7LoadImagesFromDir": LP7x7LoadImagesFromDir,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "LP7x7MediaPipeOnlyCropper": "LP7x7 MediaPipe-only Cropper (no landmark.onnx)",
    "LP7x7LoadImagesFromDir": "LP7x7 Load Images From Dir",
}
