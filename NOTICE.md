# Third-party software

This project downloads and uses (it does not include them in the repo):

| Part | Used for | License |
|---|---|---|
| [LivePortrait](https://github.com/KwaiVGI/LivePortrait) code and weights (`liveportrait/base_models`, `liveportrait/retargeting_models`) | turning the head and eyes | MIT |
| [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) | finding the face in the photo | Apache-2.0 |

LivePortrait's default face detector (InsightFace `buffalo_l`) is **not** downloaded and **not** used.
Its models are for non-commercial use only. `lookingportrait/face.py` replaces it with MediaPipe.

This is not legal advice. Check the licenses yourself before client work.
