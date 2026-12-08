#!/usr/bin/env bash
# Downloads LivePortrait (code + weights) and the MediaPipe face model into vendor/.
# Nothing from InsightFace is downloaded or used.
set -euo pipefail
cd "$(dirname "$0")"

LP_COMMIT=9b294b3d0536135442ea73cb01e6cb3ca7029dd3
PY=${PYTHON:-python3}

mkdir -p vendor

if [ ! -d vendor/LivePortrait/src ]; then
  echo "→ LivePortrait code"
  git clone --quiet https://github.com/KwaiVGI/LivePortrait.git vendor/LivePortrait
  git -C vendor/LivePortrait checkout --quiet "$LP_COMMIT"
fi

echo "→ Python packages"
$PY -m pip install -q -r requirements.txt

echo "→ LivePortrait weights (~500 MB, only the human model)"
$PY - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download(
    "KwaiVGI/LivePortrait",
    local_dir="vendor/LivePortrait/pretrained_weights",
    allow_patterns=["liveportrait/base_models/*", "liveportrait/retargeting_models/*"],
)
PY

if [ ! -f vendor/face_landmarker.task ]; then
  echo "→ MediaPipe face model"
  curl -fsSL -o vendor/face_landmarker.task \
    https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
fi

echo "→ 3D variant: depth model + matting model (~125 MB, Apache-2.0)"
if [ ! -f vendor/modnet.onnx ]; then
  curl -fsSL -o vendor/modnet.onnx.part https://huggingface.co/Xenova/modnet/resolve/main/onnx/model.onnx
  mv vendor/modnet.onnx.part vendor/modnet.onnx
fi
# only the Small model is Apache-2.0 (Base and Large are non-commercial): keep this name
$PY - <<'PY'
from transformers import AutoImageProcessor, AutoModelForDepthEstimation
name = "depth-anything/Depth-Anything-V2-Small-hf"
AutoImageProcessor.from_pretrained(name, cache_dir="vendor/hf")
AutoModelForDepthEstimation.from_pretrained(name, cache_dir="vendor/hf")
PY

echo "✓ Ready. Next: python generate.py your-photo.jpg --preview"
