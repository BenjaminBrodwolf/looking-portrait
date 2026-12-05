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
