"""Renders head poses with LivePortrait (MIT). Only the LivePortrait networks are used."""
import sys
import numpy as np
import torch

from .paths import LIVEPORTRAIT
from .face import five_points

if not (LIVEPORTRAIT / "src").exists():
    raise FileNotFoundError(f"{LIVEPORTRAIT} fehlt. Zuerst ./setup.sh ausführen.")
sys.path.insert(0, str(LIVEPORTRAIT))

from src.config.inference_config import InferenceConfig  # noqa: E402
from src.live_portrait_wrapper import LivePortraitWrapper  # noqa: E402
from src.utils.crop import crop_image, prepare_paste_back, paste_back  # noqa: E402
from src.utils.camera import get_rotation_matrix  # noqa: E402
import cv2  # noqa: E402


def pick_device(name: str) -> str:
    if name != "auto":
        return name
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class Renderer:
    def __init__(self, img_rgb: np.ndarray, lmk: np.ndarray, device: str = "auto"):
        device = pick_device(device)
        cfg = InferenceConfig(
            flag_force_cpu=(device == "cpu"),
            flag_use_half_precision=(device == "cuda"),  # fp16 on CPU gives black images
            device_id=0,
        )
        self.device = device
        self.w = LivePortraitWrapper(inference_cfg=cfg)
        self.img = img_rgb
        # same crop settings as LivePortrait's own cropper
        crop = crop_image(img_rgb, five_points(lmk), dsize=512, scale=2.3, vx_ratio=0, vy_ratio=-0.125, flag_do_rot=True)
        self.M_c2o = crop["M_c2o"]
        src = cv2.resize(crop["img_crop"], (256, 256), interpolation=cv2.INTER_AREA)
        with torch.no_grad():
            I = self.w.prepare_source(src)
            self.info = self.w.get_kp_info(I)
            self.feat = self.w.extract_feature_3d(I)
            self.x_s = self.w.transform_keypoint(self.info)
        self.mask = prepare_paste_back(cfg.mask_crop, self.M_c2o, dsize=(img_rgb.shape[1], img_rgb.shape[0]))
        self.R_s = get_rotation_matrix(self.info["pitch"], self.info["yaw"], self.info["roll"])

    def patch_box(self, pad: int = 8):
        """(x, y, w, h) of the area the head animation can change; everything outside stays the photo."""
        m = self.mask if self.mask.ndim == 2 else self.mask[..., 0]
        ys, xs = np.nonzero(m > 1e-3)
        H, W = m.shape
        x0, y0 = max(0, xs.min() - pad), max(0, ys.min() - pad)
        x1, y1 = min(W, xs.max() + 1 + pad), min(H, ys.max() + 1 + pad)
        return int(x0), int(y0), int(x1 - x0), int(y1 - y0)

    @staticmethod
    def _eyes(d, ex, ey):
        # eyeball offsets, same formulas as LivePortrait's retargeting UI
        if ex > 0:
            d[0, 11, 0] += ex * 0.0007
            d[0, 15, 0] += ex * 0.001
        else:
            d[0, 11, 0] += ex * 0.001
            d[0, 15, 0] += ex * 0.0007
        d[0, 11, 1] += ey * -0.001
        d[0, 15, 1] += ey * -0.001
        blink = -ey / 2.0
        d[0, 11, 1] += blink * -0.001
        d[0, 13, 1] += blink * 0.0003
        d[0, 15, 1] += blink * -0.001
        d[0, 16, 1] += blink * 0.0003
        return d

    @torch.no_grad()
    def render(self, look_x, look_y, yaw, pitch, eye_x, eye_y) -> np.ndarray:
        """look_x/look_y in -1..1 from the viewer's side: +x = right, +y = down."""
        info = self.info
        R_d = get_rotation_matrix(info["pitch"] + look_y * pitch, info["yaw"] - look_x * yaw, info["roll"])
        R_new = (R_d @ self.R_s.permute(0, 2, 1)) @ self.R_s
        d = self._eyes(info["exp"].clone(), -look_x * eye_x, -look_y * eye_y)
        x_d = info["scale"] * (info["kp"] @ R_new + d) + info["t"]
        x_d = self.w.stitching(self.x_s, x_d)
        out = self.w.parse_output(self.w.warp_decode(self.feat, self.x_s, x_d)["out"])[0]
        return paste_back(out, self.M_c2o, self.img, self.mask)
