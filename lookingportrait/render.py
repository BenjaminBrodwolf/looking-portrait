"""Renders head poses with LivePortrait (MIT). Only the LivePortrait networks are used."""
import sys
import numpy as np
import torch

from .paths import LIVEPORTRAIT
from .face import five_points, eye_open_ratio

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
    def __init__(self, img_rgb: np.ndarray, lmk: np.ndarray, device: str = "auto", detail: bool = True, crop_scale: float = 2.3, crop_y: float = -0.125):
        device = pick_device(device)
        cfg = InferenceConfig(
            flag_force_cpu=(device == "cpu"),
            flag_use_half_precision=(device == "cuda"),  # fp16 on CPU gives black images
            device_id=0,
        )
        self.device = device
        self.detail = detail
        self.flow_blur = 2.5
        self.w = LivePortraitWrapper(inference_cfg=cfg)
        self.img = img_rgb
        self.lmk = lmk
        # same crop settings as LivePortrait's own cropper
        crop = crop_image(img_rgb, five_points(lmk), dsize=512, scale=crop_scale, vx_ratio=0, vy_ratio=crop_y, flag_do_rot=True)
        self.M_c2o = crop["M_c2o"]
        src = cv2.resize(crop["img_crop"], (256, 256), interpolation=cv2.INTER_AREA)
        with torch.no_grad():
            I = self.w.prepare_source(src)
            self.info = self.w.get_kp_info(I)
            self.feat = self.w.extract_feature_3d(I)
            self.x_s = self.w.transform_keypoint(self.info)
        self.mask = prepare_paste_back(cfg.mask_crop, self.M_c2o, dsize=(img_rgb.shape[1], img_rgb.shape[0]))
        self.R_s = get_rotation_matrix(self.info["pitch"], self.info["yaw"], self.info["roll"])
        self.eye_ratio = eye_open_ratio(lmk)  # (1, 2): how open each eye is in the photo
        self._box = self.patch_box()
        self._flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.base = None
        self.blink = self._blink_delta()
        if detail:
            # what the model makes of the unchanged photo; the difference to the photo is the lost detail
            self.base = self._raw(0, 0, 0, 0, 0, 0)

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
        # eyeball offsets, same formulas as LivePortrait's retargeting UI.
        # ex > 0 moves the irises to the viewer's right, ey > 0 moves them up.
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

    @staticmethod
    def _smile(d, s):
        # same as LivePortrait's retargeting UI "smile" slider
        d[0, 20, 1] += s * -0.01
        d[0, 14, 1] += s * -0.02
        d[0, 17, 1] += s * 0.0065
        d[0, 17, 2] += s * 0.003
        d[0, 13, 1] += s * -0.00275
        d[0, 16, 1] += s * -0.00275
        d[0, 3, 1] += s * -0.0035
        d[0, 7, 1] += s * -0.0035
        return d

    @torch.no_grad()
    def _raw(self, look_x, look_y, yaw, pitch, eye_x, eye_y, smile=0.0, eyes_closed=0.0) -> np.ndarray:
        info = self.info
        R_d = get_rotation_matrix(info["pitch"] + look_y * pitch, info["yaw"] - look_x * yaw, info["roll"])
        R_new = (R_d @ self.R_s.permute(0, 2, 1)) @ self.R_s
        d = self._eyes(info["exp"].clone(), look_x * eye_x, -look_y * eye_y)
        if smile:
            d = self._smile(d, smile)
        x_d = info["scale"] * (info["kp"] @ R_new + d) + info["t"]
        if eyes_closed:
            x_d = x_d + self.blink * eyes_closed
        return self._decode(x_d)

    @torch.no_grad()
    def _decode(self, x_d):
        x_d = self.w.stitching(self.x_s, x_d)
        out = self.w.parse_output(self.w.warp_decode(self.feat, self.x_s, x_d)["out"])[0]
        return paste_back(out, self.M_c2o, self.img, self.mask)

    @torch.no_grad()
    def _blink_delta(self):
        """
        Keypoint change that closes both eyes. LivePortrait's eye network does the main work.
        On a turned head it closes the far eye only half, so that lid gets extra movement
        (keypoint 13 = viewer's left lid, 16 = viewer's right lid).
        """
        src = torch.tensor(np.concatenate([self.eye_ratio, [[0.0]]], 1), dtype=torch.float32, device=self.x_s.device)
        d = self.w.retarget_eye(self.x_s, src)
        yaw = float(self.info["yaw"])
        far = 16 if yaw > 0 else 13
        d[0, far, 1] -= 0.05 * min(1.0, abs(yaw) / 8)
        return d

    def _add_detail(self, out: np.ndarray) -> np.ndarray:
        """
        The model works at 512 px, so skin, lashes and knit look soft. The photo has that detail.
        Optical flow tells where each pixel of the new pose comes from in the unchanged pose.
        Where the flow fits well, the photo itself is moved there (sharp, and it also hides
        smeared bands the model sometimes draws, e.g. on a hat). Where it does not fit
        (new parts like the far side of the face, or eyes that move on their own), only the
        lost detail is added, weaker the worse the fit, so no ghost eyes appear.
        """
        x, y, w, h = self._box
        P = out[y:y + h, x:x + w].astype(np.float32)
        B = self.base[y:y + h, x:x + w].astype(np.float32)
        S = self.img[y:y + h, x:x + w].astype(np.float32)
        g = lambda a: cv2.cvtColor(a.astype(np.uint8), cv2.COLOR_RGB2GRAY)
        flow = self._flow.calc(g(P), g(B), None)  # P(p) ~ B(p + flow(p))
        flow = cv2.GaussianBlur(flow, (0, 0), self.flow_blur) if self.flow_blur else flow  # no folds or cracks
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        mx, my = gx + flow[..., 0], gy + flow[..., 1]
        warp = lambda a: cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        soft = lambda a: cv2.GaussianBlur(a, (0, 0), 2.5)
        # fit of the flow: compare the shapes (blurred), not the knit or skin texture
        err = cv2.GaussianBlur(np.abs(soft(warp(B)) - soft(P)).mean(2), (0, 0), 3)
        photo = np.clip(1.5 - err / 8.0, 0, 1)[..., None]       # take the moved photo
        detail = np.clip(1.5 - err / 16.0, 0, 1)[..., None]     # add only the lost detail
        moved = warp(S)
        mixed = P + detail * (moved - warp(B))
        res = out.copy()
        res[y:y + h, x:x + w] = np.clip(photo * moved + (1 - photo) * mixed, 0, 255).astype(np.uint8)
        return res

    def render(self, look_x, look_y, yaw, pitch, eye_x, eye_y, smile=0.0) -> np.ndarray:
        """look_x/look_y in -1..1 from the viewer's side: +x = right, +y = down."""
        out = self._raw(look_x, look_y, yaw, pitch, eye_x, eye_y, smile)
        return self._add_detail(out) if self.detail else out

    def _eye_area(self, img):
        """1 around both eyes and brows of this frame, 0 elsewhere (soft edge)."""
        from .face import landmarks, NoFaceError
        m = np.zeros(img.shape[:2], np.float32)
        try:
            p = landmarks(img)
        except NoFaceError:
            p = self.lmk
        eyes = p[[33, 133, 159, 145, 362, 263, 386, 374, 70, 105, 300, 334]]
        iod = np.linalg.norm(p[468] - p[473])
        x0, y0 = eyes.min(0) - [0.25 * iod, 0.25 * iod]
        x1, y1 = eyes.max(0) + [0.25 * iod, 0.3 * iod]
        m[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)] = 1
        return cv2.GaussianBlur(m, (0, 0), 0.08 * iod)

    def pose(self, look_x, look_y, yaw, pitch, eye_x, eye_y, blink=True, smile=0.0) -> dict:
        """
        All images for one head pose: "open", plus "blink" (eyes shut) and "smile" if asked.
        The blink image is the open image with only the eye area replaced, so the browser
        can lay a small eye strip on top of the open frame.
        """
        raw = self._raw(look_x, look_y, yaw, pitch, eye_x, eye_y)
        out = {"open": self._add_detail(raw) if self.detail else raw}
        if blink:
            shut = self._raw(look_x, look_y, yaw, pitch, eye_x, eye_y, eyes_closed=1.0)
            # where closing the eyes changes the image: take the shut eyes there, the open frame elsewhere.
            # Lost photo detail is not added on the lids: it would show the iris through them.
            diff = np.abs(shut.astype(np.float32) - raw.astype(np.float32)).max(2) * self._eye_area(raw)
            a = cv2.GaussianBlur((diff > 6).astype(np.float32), (0, 0), 4)
            a = cv2.dilate(a, np.ones((9, 9), np.uint8))
            a = np.clip(cv2.GaussianBlur(a, (0, 0), 4) * 1.5, 0, 1)[..., None]
            out["blink"] = (a * shut + (1 - a) * out["open"]).astype(np.uint8)
            out["blink_alpha"] = a[..., 0]
        if smile:
            out["smile"] = self.render(look_x, look_y, yaw, pitch, eye_x, eye_y, smile=smile)
        return out
