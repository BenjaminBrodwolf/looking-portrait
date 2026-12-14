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
from src.utils.crop import crop_image, prepare_paste_back, paste_back, _transform_img  # noqa: E402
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
    def __init__(self, img_rgb: np.ndarray, lmk: np.ndarray, device: str = "auto", detail: bool = True, crop_scale: float = 2.3, crop_y: float = -0.125,
                 region: np.ndarray | None = None, clean_eyes: bool = True, region_motion: bool = False,
                 smile_open: float = 0.0, eye_mode: str = "photo"):
        """
        region: optional map (H x W, 0..1) the user painted: 1 = may move, 0 = stays the photo.
        region_motion: use the region on the motion, not on the pixels (video mode). Closed outlines
        are filled, the edge is soft, and the photo bends smoothly into the still part instead of
        showing the moved and the unmoved face on top of each other.
        """
        device = pick_device(device)
        cfg = InferenceConfig(
            flag_force_cpu=(device == "cpu"),
            flag_use_half_precision=(device == "cuda"),  # fp16 on CPU gives black images
            device_id=0,
        )
        self.device = device
        self.detail = detail
        self.clean_eyes = clean_eyes  # no photo detail inside the eye opening (it gave a second, ghost pupil)
        # how the eyes are made when clean_eyes is on: "photo" = the photo's sharp iris is moved
        # (lids stay the photo's), "model" = the AI's own eye inside the eye opening (softer)
        self.eye_mode = eye_mode
        self.flow_blur = 2.5
        # video mode (driver7x7/animate.py): the lids move in the clip (blink, wink). Then the eye is not
        # rebuilt from the photo's open eye while it closes. Off for the still pictures of the grid.
        self.lid_motion = False
        self.smile_open = smile_open  # 0 = closed-lip smile, 1 = LivePortrait's smile with open lips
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
        self.region = None
        if region is not None:
            H, W = img_rgb.shape[:2]
            r = region.astype(np.float32)
            if r.ndim == 3:
                r = r[..., 0]
            if r.shape != (H, W):
                r = cv2.resize(r, (W, H), interpolation=cv2.INTER_LINEAR)
            self.region = np.clip(r / 255.0 if r.max() > 1.0 else r, 0, 1)
        self.eye_ratio = eye_open_ratio(lmk)  # (1, 2): how open each eye is in the photo
        self._setup_area()
        self.region_motion = region_motion and self.region is not None
        if self.region_motion:
            self.region = self._soft_region(self.region)
        self._box = self.patch_box()
        self._flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.base = None
        self.blink = self._blink_delta()
        # what the model makes of the unchanged photo: reference for the optical flow
        self.base = self._raw(0, 0, 0, 0, 0, 0)
        self.base_sq = self._square(self._crop_out)
        self._p0 = None  # face mesh of the model's unchanged pose (set by _gaze_bias)
        self._smile_now = 0.0
        self._iris_bias = self._gaze_bias()

    def _gaze_bias(self):
        """
        Where the face mesh finds the irises in the model's unchanged pose, minus where it finds
        them in the photo. The 256 px model eye is soft, and the mesh puts its iris a few pixels
        too high (about 0.4 of the iris radius on most photos). Without this correction every
        moved pose got the photo's iris placed that much too high: the eyes looked up, the lid
        covered the iris top, and a grey band of the old iris stayed below it.
        """
        from .face import landmarks, NoFaceError
        z = np.zeros((2, 2), np.float32)
        if not self.detail:
            return z
        try:
            p0 = landmarks(self.base)
        except NoFaceError:
            return z
        self._p0 = p0  # also used for the mouth of smile frames
        if not (self.clean_eyes and self.eye_mode != "model"):
            return z
        b = np.stack([p0[i] - self.lmk[i] for i in (468, 473)]).astype(np.float32)
        r = np.array([self._iris(self.lmk, i)[1] for i in (468, 473)], np.float32)
        # a sane bias is small; a large one means the mesh failed on one of the two pictures
        ok = np.linalg.norm(b, axis=1) <= 0.8 * r
        return b * ok[:, None]

    def _setup_area(self):
        """
        Where the motion goes. Inside the model's square the model decides. Outside, the motion
        does not stop at a hard edge: it fades out smoothly over some distance, so hair, neck
        and chin bend along instead of showing a kink where the model's area ends.
        """
        H, W = self.img.shape[:2]
        sq = _transform_img(np.full((512, 512), 255, np.uint8), self.M_c2o, dsize=(W, H)).astype(np.float32) / 255
        self.side = float(np.sqrt(sq.sum()))
        self.sq = sq
        e = max(3, int(0.14 * self.side))  # kernel size: the edge moves in by half of it
        core = cv2.erode((sq > 0.5).astype(np.uint8), np.ones((e, e), np.uint8))  # model edges are unreliable
        dist = cv2.distanceTransform((1 - core).astype(np.uint8), cv2.DIST_L2, 5)
        self.fade_len = 0.22 * self.side
        fall = np.exp(-(dist / self.fade_len) ** 2)
        m = self.mask if self.mask.ndim == 2 else self.mask[..., 0]
        ys, xs = np.nonzero((fall > 0.02) | (m > 1e-3))
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        self._area = (int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        sl = (slice(y0, y1), slice(x0, x1))
        self._core = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 0.015 * self.side)[sl]
        self._fall = fall[sl]

    def _soft_region(self, r):
        """Fill what a painted outline closes in, then give the region a soft edge."""
        hard = (r > 0.5).astype(np.uint8)
        H, W = hard.shape
        pad = np.pad(1 - hard, 1, constant_values=1)  # flood from the border through all unpainted parts
        cv2.floodFill(pad, np.zeros((H + 4, W + 4), np.uint8), (0, 0), 2)
        hole = (pad[1:-1, 1:-1] == 1)  # unpainted, but not reachable from the border: enclosed
        r = np.maximum(r, hole.astype(np.float32))
        sig = max(2.0, 0.03 * self.side)
        return np.clip(cv2.GaussianBlur(r.astype(np.float32), (0, 0), sig), 0, 1)

    def _square(self, crop_out):
        """The model output in the whole square it covers (no soft mask), on the photo."""
        H, W = self.img.shape[:2]
        t = _transform_img(crop_out, self.M_c2o, dsize=(W, H)).astype(np.float32)
        return self.sq[..., None] * t + (1 - self.sq[..., None]) * self.img.astype(np.float32)

    def patch_box(self, pad: int = 8):
        """(x, y, w, h) of the area the head animation can change; everything outside stays the photo."""
        if self.detail:
            box = self._area
        else:
            m = self.mask if self.mask.ndim == 2 else self.mask[..., 0]
            ys, xs = np.nonzero(m > 1e-3)
            H, W = m.shape
            x0, y0 = max(0, xs.min() - pad), max(0, ys.min() - pad)
            x1, y1 = min(W, xs.max() + 1 + pad), min(H, ys.max() + 1 + pad)
            box = int(x0), int(y0), int(x1 - x0), int(y1 - y0)
        if self.region is None:
            return box
        # only where the user allows motion: a smaller patch, so a smaller sprite
        ys, xs = np.nonzero(self.region > 0.004)
        if not len(xs):
            return box
        H, W = self.region.shape
        x0, y0 = max(box[0], xs.min() - pad), max(box[1], ys.min() - pad)
        x1, y1 = min(box[0] + box[2], xs.max() + 1 + pad), min(box[1] + box[3], ys.max() + 1 + pad)
        if x1 <= x0 or y1 <= y0:
            return box
        return int(x0), int(y0), int(x1 - x0), int(y1 - y0)

    def _limit(self, frame: np.ndarray) -> np.ndarray:
        """Keep the photo where the user's region says "stay still"; soft in between."""
        if self.region is None or (self.region_motion and self.detail):
            return frame  # with region_motion the detail step already kept the photo outside the region
        r = self.region[..., None]
        return np.clip(r * frame.astype(np.float32) + (1 - r) * self.img.astype(np.float32), 0, 255).astype(np.uint8)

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
    def _smile(d, s, mouth_open=0.0):
        # LivePortrait's retargeting UI "smile" slider. Its keypoint 20 opens the lips, and the
        # network cannot draw teeth well: a grey, blurry strip. mouth_open 0 = lips stay closed
        # (default), 1 = the slider exactly as in LivePortrait (the old way).
        d[0, 20, 1] += s * -0.01 * mouth_open
        d[0, 14, 1] += s * -0.02
        d[0, 17, 1] += s * 0.0065
        d[0, 17, 2] += s * 0.003
        d[0, 13, 1] += s * -0.00275
        d[0, 16, 1] += s * -0.00275
        d[0, 3, 1] += s * -0.0035
        d[0, 7, 1] += s * -0.0035
        return d

    @staticmethod
    def _express(d, kind):
        """More faces than the smile ("Mimik"), made like it: small moves of LivePortrait's expression points
        (the numbers come from the sliders of its retargeting UI). See EXPRESSIONS for the names."""
        if kind == "brauen":  # both eyebrows up
            d[0, 1, 1] += 0.016
            d[0, 2, 1] -= 0.016
        elif kind == "zwinkern":  # one eye shut, with a small closed-lip smile
            k = 28
            d[0, 11, 1] += k * 0.001
            d[0, 13, 1] += k * -0.0003
            d[0, 17, 0] += k * 0.0003
            d[0, 17, 1] += k * 0.0003
            d[0, 3, 1] += k * -0.0003
            d[0, 14, 1] += 0.35 * -0.02  # the mouth of a small smile (lips closed)
            d[0, 17, 1] += 0.35 * 0.0065
            d[0, 3, 1] += 0.35 * -0.0035
            d[0, 7, 1] += 0.35 * -0.0035
        elif kind == "skeptisch":  # eyebrows pulled together and down
            k = -18
            d[0, 1, 0] += k * -0.001
            d[0, 2, 0] += k * 0.001
            d[0, 1, 1] += k * 0.0003
            d[0, 2, 1] += k * -0.0003
        elif kind in Renderer._MORE_FACES:  # stronger, funny faces (export.MORE_EXPRESSIONS): point, axis -> move
            for (i, j), v in Renderer._MORE_FACES[kind].items():
                d[0, i, j] += v
        else:
            raise ValueError(f"unknown expression {kind}")
        return d

    _MORE_FACES = {
        "augenauf": {(1, 1): 0.02, (2, 1): -0.02, (11, 1): -0.012, (15, 1): -0.012},  # eyes wide open, brows up
        "schreck": {(1, 1): 0.024, (2, 1): -0.024, (11, 1): -0.016, (15, 1): -0.016, (14, 1): 0.014, (3, 1): -0.007, (7, 1): -0.007, (17, 2): -0.007},  # the same + a small tight mouth
        "schielen": {(11, 0): 0.022, (15, 0): -0.022},  # cross-eyed
        "kuss": {(14, 1): 0.022, (3, 1): -0.011, (7, 1): -0.011, (17, 2): -0.011},  # lips pursed (point 19 "pouting" tears a line into the cheek: not used)
        "schmollen": {(14, 1): 0.03, (17, 1): -0.01, (3, 1): 0.006, (7, 1): 0.006, (1, 0): 0.018, (2, 0): -0.018, (1, 1): -0.0054, (2, 1): 0.0054},  # mouth corners down, brows together
        "boese": {(1, 0): 0.034, (2, 0): -0.034, (1, 1): -0.022, (2, 1): 0.022, (14, 1): 0.02, (17, 1): -0.006},  # angry: brows down and together, tight mouth
        "grinsen": {(14, 1): -0.03, (17, 1): 0.01, (17, 2): 0.0045, (13, 1): -0.004, (16, 1): -0.004, (3, 1): -0.005, (7, 1): -0.005, (1, 1): 0.014, (2, 1): -0.014},  # broad grin, lips closed, brows up
        "traurig": {(1, 0): 0.03, (2, 0): -0.03, (1, 1): -0.009, (2, 1): 0.009},  # inner brow ends up (sad puppy)
    }

    @torch.no_grad()
    def _raw(self, look_x, look_y, yaw, pitch, eye_x, eye_y, smile=0.0, eyes_closed=0.0, express="") -> np.ndarray:
        info = self.info
        R_d = get_rotation_matrix(info["pitch"] + look_y * pitch, info["yaw"] - look_x * yaw, info["roll"])
        R_new = (R_d @ self.R_s.permute(0, 2, 1)) @ self.R_s
        d = self._eyes(info["exp"].clone(), look_x * eye_x, -look_y * eye_y)
        if smile:
            d = self._smile(d, smile, self.smile_open)
        if express:
            d = self._express(d, express)
        x_d = info["scale"] * (info["kp"] @ R_new + d) + info["t"]
        if eyes_closed:
            x_d = x_d + self.blink * eyes_closed
        return self._decode(x_d)

    @torch.no_grad()
    def _decode(self, x_d):
        x_d = self.w.stitching(self.x_s, x_d)
        out = self.w.parse_output(self.w.warp_decode(self.feat, self.x_s, x_d)["out"])[0]
        self._crop_out = out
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

    def detail_flow(self) -> np.ndarray:
        """Step 1 of _add_detail alone, for the model output of the last _decode() call. Video mode
        computes it for all frames first and smooths it over time (see driver7x7/animate.py)."""
        x, y, w, h = self._area
        sl = (slice(y, y + h), slice(x, x + w))
        g = lambda a: cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
        flow = self._flow.calc(g(self._square(self._crop_out)[sl]), g(self.base_sq[sl]), None)  # P(p) ~ B(p + flow(p))
        return cv2.GaussianBlur(flow, (0, 0), self.flow_blur) if self.flow_blur else flow  # no folds or cracks

    def _add_detail(self, out: np.ndarray, flow: np.ndarray | None = None) -> np.ndarray:
        """
        Makes the final frame from the model output of the last _raw() call.
        flow: the result of detail_flow() if it was made before (video mode), else it is made here.

        1. Optical flow tells where each pixel of the new pose comes from in the unchanged pose.
        2. Outside the model's square the flow is carried on and fades out slowly, so hair,
           neck and shoulders bend along smoothly (no kink, the chin area moves too).
        3. The photo is moved along this flow: sharp skin, lashes, knit and hair.
        4. Where the flow does not fit (new parts like the far side of the face, or eyes that
           move on their own), the model output is used, with only the lost detail added,
           weaker the worse the fit, so no ghost eyes appear.
        """
        x, y, w, h = self._area
        sl = (slice(y, y + h), slice(x, x + w))
        P = self._square(self._crop_out)[sl]
        B = self.base_sq[sl]
        S = self.img[sl].astype(np.float32)
        if flow is None:
            flow = self.detail_flow()
        # carry the motion of the head outwards (normalized blur), fading with distance
        c = self._core
        sig = 0.06 * self.side
        num = cv2.GaussianBlur(flow * c[..., None], (0, 0), sig)
        den = cv2.GaussianBlur(c, (0, 0), sig)
        out_flow = num / np.maximum(den, 1e-3)[..., None]
        near = np.clip(den / 0.5, 0, 1)  # where the blur reached, use it; beyond, keep spreading the edge value
        far_flow = (cv2.GaussianBlur(out_flow * near[..., None], (0, 0), 3 * sig)
                    / np.maximum(cv2.GaussianBlur(near, (0, 0), 3 * sig), 1e-3)[..., None])
        out_flow = near[..., None] * out_flow + (1 - near[..., None]) * far_flow
        flow = c[..., None] * flow + (1 - c[..., None]) * out_flow * self._fall[..., None]
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        mx, my = gx + flow[..., 0], gy + flow[..., 1]
        warp = lambda a: cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        soft = lambda a: cv2.GaussianBlur(a, (0, 0), 2.5)
        moved = warp(S)
        wB = warp(B)
        # fit of the flow: compare the shapes (blurred), not the knit or skin texture
        err = np.abs(soft(wB) - soft(P)).max(2)
        err = cv2.dilate(err, np.ones((5, 5), np.uint8))       # a small dark spot must count fully
        err = cv2.GaussianBlur(err, (0, 0), 3)
        photo = np.clip(1.5 - err / 8.0, 0, 1)[..., None]       # take the moved photo
        detail = np.clip(1.5 - err / 16.0, 0, 1)[..., None]     # add only the lost detail
        inside = photo * moved + (1 - photo) * (P + detail * (moved - wB))
        # The fit check runs on the whole reliable part of the model's square, not only on the
        # face mask: at the face edge the flow sometimes pulls hair pixels onto the cheek
        # (dark spots). There the model output wins.
        if self.clean_eyes:
            before = inside
            if self.eye_mode == "model":
                inside = self._model_eyes(out, inside, P, (x, y, w, h))
            else:
                inside = self._clean_eyes(out, inside, P, (x, y, w, h), moved)
            if self.lid_motion:
                inside = self._closing_eyes(out, before, inside, (x, y, w, h), moved)
        if self._smile_now and self.clean_eyes:
            inside = self._clean_mouth(out, inside, (x, y, w, h), flow)
        if self.region_motion:  # outside the region the motion fades to zero: one continuous picture
            rr = self.region[sl]
            flow = flow * rr[..., None]
            c = c * rr
            mx, my = gx + flow[..., 0], gy + flow[..., 1]
            moved = cv2.remap(S, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        k = c[..., None]
        res = self.img.copy()
        res[sl] = np.clip(k * inside + (1 - k) * moved, 0, 255).astype(np.uint8)
        return res

    # eye opening outlines (MediaPipe face mesh), and iris centre + 4 rim points
    EYE_RING = ((33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7),
                (362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382))

    def _iris(self, q, iris):
        """Centre and radius of one iris (MediaPipe: centre + 4 rim points)."""
        return q[iris], float(np.linalg.norm(q[iris + 1:iris + 5] - q[iris], axis=1).mean())

    def _model_eyes(self, out, inside, P, area):
        """
        The AI's own eye inside the eye opening (the way of settings version 7). Softer, and
        its narrower eye opening can show a second lower lid, but it never mixes two irises.
        """
        from .face import landmarks, NoFaceError
        try:
            p = landmarks(out)
        except NoFaceError:
            return inside
        x, y, w, h = area
        off = np.array([x, y], np.float32)
        iod = float(np.linalg.norm(p[468] - p[473]))
        if iod < 8:
            return inside
        ball = np.zeros((h, w), np.float32)
        for ring, iris in zip(self.EYE_RING, (468, 473)):
            # how far the iris moved inside its eye, compared with the photo (share of the eye width).
            # Not moved = the sharp photo fits and stays; moved = model output.
            rel = lambda q: (q[iris] - q[[ring[0], ring[8]]].mean(0)) / (np.linalg.norm(q[ring[0]] - q[ring[8]]) + 1e-6)
            moved = float(np.clip(np.linalg.norm(rel(p) - rel(self.lmk)) / 0.03, 0, 1))
            if moved > 0:
                cv2.fillPoly(ball, [np.round(p[list(ring)] - off).astype(np.int32)], moved)
        ball = cv2.GaussianBlur(ball, (0, 0), max(0.6, 0.012 * iod))
        clean = P + 0.6 * (P - cv2.GaussianBlur(P, (0, 0), max(1.0, 0.02 * iod)))
        b = ball[..., None]
        return b * clean + (1 - b) * inside

    LID = ((159, 145, 33, 133), (386, 374, 362, 263))  # upper lid, lower lid, two corners

    def _closing_eyes(self, out, before, after, area, moved):
        """
        Video mode: an eye that closes (blink, wink). _clean_eyes puts the photo's open iris into the
        eye opening of the moved photo, so the pupil stayed where the lid should be. For an eye that
        is clearly less open than in the photo, the frame from before that step is used: there the
        fit check has already taken the model's closed lid.
        """
        from .face import landmarks, NoFaceError
        x, y, w, h = area
        full = self.img.copy()
        full[y:y + h, x:x + w] = np.clip(moved, 0, 255).astype(np.uint8)
        try:
            p = landmarks(out)
            q = landmarks(full)
        except NoFaceError:
            return before  # no face found in a frame: often both eyes shut. Never the photo's open iris then.
        off = np.array([x, y], np.float32)
        iod = float(np.linalg.norm(q[468] - q[473]))
        if iod < 8:
            return after
        opened = lambda a, i: float(np.linalg.norm(a[i[0]] - a[i[1]]) / (np.linalg.norm(a[i[2]] - a[i[3]]) + 1e-6))
        m = np.zeros((h, w), np.float32)
        for ring, lid in zip(self.EYE_RING, self.LID):
            rel = opened(p, lid) / max(opened(self.lmk, lid), 1e-3)
            t = float(np.clip((0.88 - rel) / 0.2, 0, 1))
            t = t * t * (3 - 2 * t)
            if t <= 0:
                continue
            one = np.zeros((h, w), np.uint8)
            for a in (p, q):
                cv2.fillPoly(one, [np.round(a[list(ring)] - off).astype(np.int32)], 1)
            k = 2 * int(round(0.14 * iod)) + 1  # lids, lashes and the reflex clean-up around the opening
            one = cv2.dilate(one, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).astype(np.float32)
            m = np.maximum(m, t * cv2.GaussianBlur(one, (0, 0), max(1.0, 0.03 * iod)))
        m = m[..., None]
        return m * before + (1 - m) * after

    def _clean_eyes(self, out, inside, P, area, moved):
        """
        Inside the eye opening the eyeball turns on its own, so the moved photo does not fit there.
        - The eye keeps the lids of the moved PHOTO, so the lid lines match the skin around
          them (no second lower lid from the model's own, narrower eye).
        - The photo's own sharp iris is put where the model looks. The model's eye (soft,
          256 px network, often a smeared pupil) only fills small gaps: iris parts the lid hid
          in the photo, and the white where the photo's iris was. For that it is first bent so
          that its eye opening lies on the photo's.
        """
        from .face import landmarks, NoFaceError
        x, y, w, h = area
        full = self.img.copy()
        full[y:y + h, x:x + w] = np.clip(moved, 0, 255).astype(np.uint8)
        try:
            p = landmarks(out)    # model: where the eyes look
            q = landmarks(full)   # moved photo: where the eye openings and the old irises are
        except NoFaceError:
            return inside
        off = np.array([x, y], np.float32)
        iod = float(np.linalg.norm(q[468] - q[473]))
        if iod < 8:
            return inside
        S = self.img[y:y + h, x:x + w].astype(np.float32)
        clean = P + 0.6 * (P - cv2.GaussianBlur(P, (0, 0), max(1.0, 0.02 * iod)))  # the model eye is soft
        edge = max(0.6, 0.012 * iod)
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        for ring, iris, bias in zip(self.EYE_RING, (468, 473), self._iris_bias):
            ring = list(ring)
            # the gaze (the mesh moves the eye corners with the iris, so not relative), without the
            # mesh's own offset on the model eye (see _gaze_bias)
            c_new = p[iris] - off - bias
            c_old, r_old = self._iris(self.lmk, iris)
            c_old = c_old - off
            c_mov, r_mov = self._iris(q, iris)
            c_mov = c_mov - off
            s = float(np.clip(r_mov / max(r_old, 1e-3), 0.85, 1.15))
            r_new = s * r_old
            opening = np.zeros((h, w), np.float32)
            cv2.fillPoly(opening, [np.round(q[ring] - off).astype(np.int32)], 1.0)
            # 1. the old iris (where the head motion put it) goes away: the white of the eye from
            #    the left and right of it in the same row (the white is shaded from top to bottom)
            hole = (((gx - c_mov[0]) ** 2 + (gy - c_mov[1]) ** 2) <= (1.25 * max(r_mov, r_new)) ** 2).astype(np.float32)
            e = 2 * max(1, int(round(0.03 * iod))) + 1  # keep lid line and lashes out of the white
            white = cv2.erode(opening, np.ones((e, e), np.uint8)) * (1 - hole)
            moved_by = float(np.linalg.norm(c_new - c_mov)) / max(r_mov, 1e-3)
            # all or nothing: a half-way mix lays the moved eye and the photo's eye on top of each
            # other (two irises, two light reflexes, blurry). Even a small move is better done fully.
            amount = 1.0 if moved_by >= 0.04 else 0.0
            if amount <= 0:
                continue  # the iris hardly moved against the photo: the moved photo is already right
            sx = max(2.0, 1.2 * r_mov)
            # bright pixels count more: the white itself, not the shadow under the lid or lashes
            lum = inside.mean(2) / 255.0
            white = white * (0.05 + lum ** 4)
            num = cv2.GaussianBlur(inside * white[..., None], (0, 0), sigmaX=sx, sigmaY=1.0)
            den = cv2.GaussianBlur(white, (0, 0), sigmaX=sx, sigmaY=1.0)
            num2 = cv2.GaussianBlur(inside * white[..., None], (0, 0), sx)
            den2 = cv2.GaussianBlur(white, (0, 0), sx)
            ok = np.clip(den / (0.05 * max(float(white.max()), 1e-3)), 0, 1)[..., None]
            fill = ok * num / np.maximum(den, 1e-4)[..., None] + (1 - ok) * num2 / np.maximum(den2, 1e-4)[..., None]
            hs = cv2.GaussianBlur(hole, (0, 0), edge)[..., None]
            eye = hs * fill + (1 - hs) * inside
            # 2. the model's iris, scaled to the photo's iris size, for iris parts the lid hid in the photo
            pm, r_p = self._iris(p, iris)
            pm = pm - off - bias
            k = r_new / max(r_p, 1e-3)
            T = np.float32([[k, 0, c_new[0] - k * pm[0]], [0, k, c_new[1] - k * pm[1]]])
            model_iris = cv2.warpAffine(clean, T, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            # the model draws its own light reflex. It lands next to the photo's reflex (two white
            # spots in one eye), so the model iris may not be brighter than the photo's iris itself.
            ring_old = (((gx - c_old[0]) ** 2 + (gy - c_old[1]) ** 2) <= (0.9 * r_old) ** 2)
            ring_old &= cv2.erode(cv2.fillPoly(np.zeros((h, w), np.uint8), [np.round(self.lmk[ring] - off).astype(np.int32)], 1),
                                  np.ones((3, 3), np.uint8)) > 0
            if ring_old.sum() > 10:
                lum_m = model_iris.mean(2)
                cap = float(np.percentile(S.mean(2)[ring_old], 75))
                model_iris = model_iris * np.minimum(1.0, cap / np.maximum(lum_m, 1.0))[..., None]
            dn = cv2.GaussianBlur((((gx - c_new[0]) ** 2 + (gy - c_new[1]) ** 2) <= (0.97 * r_new) ** 2).astype(np.float32),
                                  (0, 0), edge)[..., None]
            eye = dn * model_iris + (1 - dn) * eye
            # 3. the photo's sharp iris (only what was visible in the photo), moved there
            M = np.float32([[s, 0, c_new[0] - s * c_old[0]], [0, s, c_new[1] - s * c_old[1]]])
            seen = np.zeros((h, w), np.float32)
            cv2.fillPoly(seen, [np.round(self.lmk[ring] - off).astype(np.int32)], 1.0)
            seen = cv2.erode(seen, np.ones((3, 3), np.uint8))
            have = cv2.GaussianBlur(seen * (((gx - c_old[0]) ** 2 + (gy - c_old[1]) ** 2) <= (1.04 * r_old) ** 2),
                                    (0, 0), edge)
            have = cv2.warpAffine(have, M, (w, h), flags=cv2.INTER_LINEAR)[..., None]
            iris_px = cv2.warpAffine(S, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
            eye = have * iris_px + (1 - have) * eye
            # cut to the eye opening of the moved photo. Where the iris hardly moved against the
            # photo (e.g. the middle pose), the moved photo is already right: keep it untouched.
            ball = cv2.GaussianBlur(opening, (0, 0), edge)[..., None] * amount
            inside = ball * eye + (1 - ball) * inside
            # The mesh's eye opening often ends a little below the real upper lid. The photo's
            # light reflex sits high on the iris, so a piece of it stays just above the opening:
            # a second white spot over the new iris. Paint such bright leftovers out from their
            # surroundings (the new iris brings its own reflex).
            kd = 2 * max(e, int(round(0.5 * r_mov))) + 1
            around = ((((gx - c_mov[0]) ** 2 + (gy - c_mov[1]) ** 2) <= (1.4 * r_mov) ** 2)
                      | (((gx - c_old[0]) ** 2 + (gy - c_old[1]) ** 2) <= (1.4 * r_old) ** 2))
            zone = (cv2.dilate(opening, np.ones((kd, kd), np.uint8)) > 0) & around & (ball[..., 0] < 0.9)
            if zone.sum() > 10:
                lum_z = np.clip(inside.mean(2), 0, 255)
                med = float(np.median(lum_z[zone]))
                spot = zone & (lum_z > max(160.0, med + 0.35 * (255 - med)))
                # where the photo's own reflex went with the head motion, a softer (greyer) rest
                # of it counts too
                disk = (((gx - c_old[0]) ** 2 + (gy - c_old[1]) ** 2) <= (1.1 * r_old) ** 2) & (gy < c_old[1])
                lum_s = S.mean(2)
                if disk.any():
                    ref = (disk & (lum_s > max(170.0, float(np.median(lum_s[disk])) + 0.5 * (255 - float(np.median(lum_s[disk])))))).astype(np.uint8)
                    d = c_mov - c_old
                    ref = cv2.warpAffine(ref, np.float32([[1, 0, d[0]], [0, 1, d[1]]]), (w, h), flags=cv2.INTER_NEAREST)
                    ref = cv2.dilate(ref, np.ones((5, 5), np.uint8)) > 0
                    spot |= zone & ref & (lum_z > med + 0.12 * (255 - med))
                spot = spot.astype(np.uint8)
                if spot.any():
                    spot = cv2.dilate(spot, np.ones((5, 5), np.uint8)) * (ball[..., 0] < 0.9)
                    fixed = cv2.inpaint(np.clip(inside, 0, 255).astype(np.uint8), spot.astype(np.uint8), 3,
                                        cv2.INPAINT_TELEA).astype(np.float32)
                    inside = amount * fixed + (1 - amount) * inside
        return inside

    LIPS_OUT = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146)
    LIPS_IN = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)

    def _clean_mouth(self, out, inside, area, flow):
        """
        Smile frames: the model changes the shape of the lips, so the moved photo does not fit
        there and the frame mixed the soft model mouth with the photo's lip lines at the old
        place (a second, blurry lip line). Instead the photo's own sharp lips are bent into the
        model's smiling lip shape (lip points of the face mesh), and around the mouth the bend
        fades into the normal head motion.
        """
        from scipy.interpolate import RBFInterpolator
        from .face import landmarks, NoFaceError
        if self._p0 is None:
            return inside
        try:
            p = landmarks(out)
        except NoFaceError:
            return inside
        x, y, w, h = area
        off = np.array([x, y], np.float32)
        idx = list(self.LIPS_OUT) + list(self.LIPS_IN)
        bias = self._p0[idx] - self.lmk[idx]       # the mesh's own offset on the model face
        tgt = p[idx] - bias - off                   # where the lip points go in this frame
        src = self.lmk[idx] - off                   # where they are in the photo
        # the inner lip line: the model's position, but the photo's opening. A smile with closed
        # lips must not stretch the thin dark line between the lips into a dark band.
        up = [idx.index(i) for i in (191, 80, 81, 82, 13, 312, 311, 310, 415)]
        lo = [idx.index(i) for i in (95, 88, 178, 87, 14, 317, 402, 318, 324)]
        mid = (tgt[up] + tgt[lo]) / 2
        gap = src[lo] - src[up]
        tgt[up] = mid - gap / 2
        tgt[lo] = mid + gap / 2
        mw = float(np.linalg.norm(tgt[0] - tgt[10]))
        if mw < 10:
            return inside
        # anchors around the mouth: there the normal head motion (the flow) holds
        c = tgt[:20].mean(0)
        ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
        anc = np.stack([c[0] + 0.95 * mw * np.cos(ang), c[1] + 0.65 * mw * np.sin(ang)], 1)
        anc = np.clip(anc, 0, [w - 1, h - 1]).astype(np.float32)
        fa = flow[anc[:, 1].astype(int), anc[:, 0].astype(int)]
        pts = np.concatenate([tgt, anc])
        vals = np.concatenate([src - tgt, fa])
        x0, y0 = np.floor(np.maximum(c - 1.1 * mw, 0)).astype(int)
        x1, y1 = np.ceil(np.minimum(c + 1.1 * mw, [w, h])).astype(int)
        gx, gy = np.meshgrid(np.arange(x0, x1, dtype=np.float32), np.arange(y0, y1, dtype=np.float32))
        q = np.stack([gx.ravel(), gy.ravel()], 1)
        d = RBFInterpolator(pts, vals, kernel="thin_plate_spline", smoothing=1.0)(q).reshape(gy.shape + (2,)).astype(np.float32)
        S = self.img[y:y + h, x:x + w].astype(np.float32)
        lips = cv2.remap(S, gx + d[..., 0], gy + d[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        m = np.zeros((h, w), np.float32)
        cv2.fillPoly(m, [np.round(tgt[:20]).astype(np.int32)], 1.0)
        k = max(3, int(0.25 * mw)) | 1
        m = cv2.dilate(m, np.ones((k, k), np.uint8))
        m = cv2.GaussianBlur(m, (0, 0), 0.07 * mw)[y0:y1, x0:x1, None]
        res = inside.copy()
        res[y0:y1, x0:x1] = m * lips + (1 - m) * inside[y0:y1, x0:x1]
        return res

    def render(self, look_x, look_y, yaw, pitch, eye_x, eye_y, smile=0.0, express="") -> np.ndarray:
        """look_x/look_y in -1..1 from the viewer's side: +x = right, +y = down."""
        out = self._raw(look_x, look_y, yaw, pitch, eye_x, eye_y, smile, express=express)
        self._smile_now = smile or (1.0 if express else 0.0)  # the mouth of every expression is cleaned like the smile's
        lids, self.lid_motion = self.lid_motion, self.lid_motion or bool(express)  # a wink closes one eye: no photo iris on its lid
        try:
            return self._limit(self._add_detail(out) if self.detail else out)
        finally:
            self._smile_now = 0.0
            self.lid_motion = lids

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

    def pose(self, look_x, look_y, yaw, pitch, eye_x, eye_y, blink=True, smile=0.0, express=()) -> dict:
        """
        All images for one head pose: "open", plus "blink" (eyes shut), "smile" and "x-<name>" (more
        expressions, names from EXPRESSIONS) if asked.
        The blink image is the open image with only the eye area replaced, so the browser
        can lay a small eye strip on top of the open frame.
        """
        raw = self._raw(look_x, look_y, yaw, pitch, eye_x, eye_y)
        out = {"open": self._limit(self._add_detail(raw) if self.detail else raw)}
        if blink:
            shut = self._raw(look_x, look_y, yaw, pitch, eye_x, eye_y, eyes_closed=1.0)
            # where closing the eyes changes the image: take the shut eyes there, the open frame elsewhere.
            # Lost photo detail is not added on the lids: it would show the iris through them.
            diff = np.abs(shut.astype(np.float32) - raw.astype(np.float32)).max(2) * self._eye_area(raw)
            a = cv2.GaussianBlur((diff > 6).astype(np.float32), (0, 0), 4)
            a = cv2.dilate(a, np.ones((9, 9), np.uint8))
            a = np.clip(cv2.GaussianBlur(a, (0, 0), 4) * 1.5, 0, 1)[..., None]
            if self.region is not None:
                a = a * self.region[..., None]
            out["blink"] = (a * shut + (1 - a) * out["open"]).astype(np.uint8)
            out["blink_alpha"] = a[..., 0]
        if smile:
            out["smile"] = self.render(look_x, look_y, yaw, pitch, eye_x, eye_y, smile=smile)
        for kind in express:
            out["x-" + kind] = self.render(look_x, look_y, yaw, pitch, eye_x, eye_y, express=kind)
        return out
