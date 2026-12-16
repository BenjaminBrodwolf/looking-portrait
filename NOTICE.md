# Third-party software

This project downloads and uses (it does not include them in the repo):

| Part | Used for | License |
|---|---|---|
| [LivePortrait](https://github.com/KwaiVGI/LivePortrait) code and weights (`liveportrait/base_models`, `liveportrait/retargeting_models`) | turning the head and eyes | MIT |
| [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) | finding the face in the photo | Apache-2.0 |

LivePortrait's default face detector (InsightFace `buffalo_l`) is **not** downloaded and **not** used.
Its models are for non-commercial use only. `lookingportrait/face.py` replaces it with MediaPipe.

This is not legal advice. Check the licenses yourself before client work.

## driver7x7 (7×7 from a reference clip)

Uses the same LivePortrait (MIT) and MediaPipe (Apache-2.0) parts. The optional ComfyUI route
(ComfyUI GPL-3.0, ComfyUI-LivePortraitKJ MIT) is described with its licenses in
[driver7x7/README.md](driver7x7/README.md). KJ's own croppers load `landmark.onnx` (non-commercial);
driver7x7 ships its own MediaPipe-only cropper node instead.

The video mode (`driver7x7/animate.py`, `video_job.py`) uses the same two parts. The finished video
is written with the `ffmpeg` program when it is installed (the editor's Docker image installs the
Debian package; ffmpeg is called as a separate program and is not part of this repository), else
with OpenCV as WebM (VP9).

## 3D variant (generate3d.py, lookingportrait/head3d.py)

Does not use LivePortrait. It downloads and uses:

| Part | Used for | License |
|---|---|---|
| [Depth Anything V2 **Small**](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf) | depth of every pixel | Apache-2.0 |
| [MODNet](https://github.com/ZHKKKe/MODNet) (ONNX file from `Xenova/modnet`) | cutting the person out, with fine hair | Apache-2.0 |
| [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) | face position and true face depth scale | Apache-2.0 |
| OpenCV, transformers, onnxruntime | image maths, running the models | Apache-2.0 / Apache-2.0 / MIT |

**Do not swap in** Depth Anything V2 *Base* or *Large* (CC-BY-NC-4.0), Apple Depth Pro (research licence),
RMBG (non-commercial) or FLAME-based face models such as DECA/EMOCA (non-commercial). They are not used here.
The browser part (`web/looking-portrait-3d.js`) is plain WebGL with no library.

## Visitors per country (lookingportrait/visits.py)

The editor server finds the country of a web site visitor from the IP address with the
[IP to Country Lite](https://db-ip.com/db/download/ip-to-country-lite) database by [DB-IP](https://db-ip.com),
licence CC BY 4.0 (commercial use is allowed; the name DB-IP must be shown, it is on the admin page «Statistik»).
The file is not in this repository; the server downloads it once a month.
