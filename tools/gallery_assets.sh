#!/usr/bin/env bash
# Website gallery (site/galerie/): export one rendered head in two sizes + a still picture.
#   tools/gallery_assets.sh monalisa "Mona Lisa von Leonardo da Vinci"
# ZOOM=1.98 in front, when the head was rendered with another --zoom (the same value, or all frames are made again).
# Needs fotos/<name>.jpg and the frames of an earlier run in work/<name>/ (python generate.py fotos/<name>.jpg --name <name>).
# The frames are reused, so this takes about a minute. Big = 420 px per frame (desktop), s/ = 300 px (phones).
set -euo pipefail
cd "$(dirname "$0")/.."
n=$1; alt=${2:-}
tmp=$(mktemp -d)
for v in "420 72 $tmp/big" "300 70 $tmp/small"; do
  set -- $v
  python generate.py "fotos/$n.jpg" --name "$n" --alt "$alt" ${ZOOM:+--zoom $ZOOM} --size "$1" --quality "$2" --out "$3" > /dev/null
done
dst=site/galerie/$n
rm -rf "$dst"; mkdir -p "$dst/s"
cp "$tmp/big/$n/"{manifest.json,*.webp} "$dst/"
cp "$tmp/small/$n/"{manifest.json,*.webp} "$dst/s/"
python - "$n" <<'PY'
import sys
from PIL import Image
n = sys.argv[1]
Image.open(f"work/{n}/3_3.png").convert("RGB").resize((480, 480), Image.LANCZOS).save(f"site/galerie/{n}/poster.jpg", quality=82)
PY
rm -rf "$tmp"
du -sh "$dst"
