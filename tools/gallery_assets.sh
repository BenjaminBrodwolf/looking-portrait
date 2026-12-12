#!/usr/bin/env bash
# Website gallery (site/galerie/): export one rendered head in two sizes + a still picture.
#   tools/gallery_assets.sh monalisa "Mona Lisa von Leonardo da Vinci"
# ZOOM=1.98 EYES=old in front, when the head was rendered with another --zoom / --eyes (the same values, or all frames are made again).
# ARGS="--no-body --yaw 16 --pitch 9 --pitch-up 7 --eye-x 14 --eye-y 9" WORK=work3 in front: the other render settings and the frame folder of that render.
# SMOOTH=4 in front: smoother motion map (tools/sprite_slim.py --flow-smooth). Needed for a strong turn (--yaw 16): else fine waves on cracks and streaks at the head edge.
# FACE=schreck in front: one more face (generate.py --expressions), shown when the torch shines on the painting (data-face in site/index.html).
# Paintings: render with --eyes old (the painted eyes stay; "photo" smears brush strokes).
# The site caches pictures for 7 days: changed pictures go to a new folder (V=v5 -> site/galerie/v5/<name>/).
# Needs fotos/<name>.jpg and the frames of an earlier run in work/<name>/ (python generate.py fotos/<name>.jpg --name <name>).
# Sprites are exported at quality 100 and then made small by tools/sprite_slim.py (it finds the smallest quality that is at least as good as plain quality 72; Q=88 in front sets it by hand).
# The frames are reused, so this takes a few minutes. Big = 600 px per frame (desktop, sharp on 2x screens), s/ = 420 px (phones).
set -euo pipefail
cd "$(dirname "$0")/.."
n=$1; alt=${2:-}
tmp=$(mktemp -d)
for v in "600 100 $tmp/big" "420 100 $tmp/small"; do
  set -- $v
  python generate.py "fotos/$n.jpg" --name "$n" --alt "$alt" ${ZOOM:+--zoom $ZOOM} ${EYES:+--eyes $EYES} ${ARGS:-} ${FACE:+--expressions $FACE} --work "${WORK:-work}" --size "$1" --quality "$2" --out "$3" > /dev/null
done
dst=site/galerie/${V:+$V/}$n
rm -rf "$dst"; mkdir -p "$dst/s"
for v in "big $dst" "small $dst/s"; do
  set -- $v
  # the gallery runs with sharp="1": only the middle frame and the eyes of the others must be sharp (files 4x smaller)
  python tools/sprite_slim.py "$tmp/$1/$n" ${Q:+--quality $Q} ${SMOOTH:+--flow-smooth $SMOOTH}
  # the wall shows heads only: without the body model the player does not ask for its files
  python -c 'import json,sys; p=sys.argv[1]; m=json.load(open(p)); m.pop("body",None); (m.get("player") or {}).pop("body",None); open(p,"w").write(json.dumps(m,ensure_ascii=False,indent=1))' "$tmp/$1/$n/manifest.json"
  cp "$tmp/$1/$n/"{manifest.json,$n.webp,$n-flow.webp,$n-smile.webp,$n-smile-flow.webp} "$2/"
  if [ -n "${FACE:-}" ]; then cp "$tmp/$1/$n/$n-x-"*.webp "$2/"; fi
done
python - "$n" "$dst" "${WORK:-work}" <<'PY'
import sys
from PIL import Image
n, dst, work = sys.argv[1:]
Image.open(f"{work}/{n}/3_3.png").convert("RGB").resize((480, 480), Image.LANCZOS).save(f"{dst}/poster.jpg", quality=82)
PY
rm -rf "$tmp"
du -sh "$dst"
