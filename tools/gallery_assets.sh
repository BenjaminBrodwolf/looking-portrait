#!/usr/bin/env bash
# Website gallery (site/galerie/): export one rendered head in two sizes + a still picture.
#   tools/gallery_assets.sh monalisa "Mona Lisa von Leonardo da Vinci"
# ZOOM=1.98 EYES=old in front, when the head was rendered with another --zoom / --eyes (the same values, or all frames are made again).
# Paintings: render with --eyes old (the painted eyes stay; "photo" smears brush strokes).
# The site caches pictures for 7 days: changed pictures go to a new folder (V=v2 -> site/galerie/v2/<name>/).
# Needs fotos/<name>.jpg and the frames of an earlier run in work/<name>/ (python generate.py fotos/<name>.jpg --name <name>).
# The frames are reused, so this takes about a minute. Big = 600 px per frame (desktop, sharp on 2x screens), s/ = 420 px (phones).
set -euo pipefail
cd "$(dirname "$0")/.."
n=$1; alt=${2:-}
tmp=$(mktemp -d)
for v in "600 72 $tmp/big" "420 70 $tmp/small"; do
  set -- $v
  python generate.py "fotos/$n.jpg" --name "$n" --alt "$alt" ${ZOOM:+--zoom $ZOOM} ${EYES:+--eyes $EYES} --size "$1" --quality "$2" --out "$3" > /dev/null
done
dst=site/galerie/${V:+$V/}$n
rm -rf "$dst"; mkdir -p "$dst/s"
cp "$tmp/big/$n/"{manifest.json,*.webp} "$dst/"
cp "$tmp/small/$n/"{manifest.json,*.webp} "$dst/s/"
python - "$n" "$dst" <<'PY'
import sys
from PIL import Image
n, dst = sys.argv[1:]
Image.open(f"work/{n}/3_3.png").convert("RGB").resize((480, 480), Image.LANCZOS).save(f"{dst}/poster.jpg", quality=82)
PY
rm -rf "$tmp"
du -sh "$dst"
