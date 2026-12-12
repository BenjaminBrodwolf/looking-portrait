Gallery on the landing page (rooms «Alte Meister» and «Mimik»).

- `<name>/` one painting: sprite + flow + smile + smile-flow + manifest.json (600 px frames), `s/` the same with 420 px. Current files live in `v4/<name>/`, made small by `tools/sprite_slim.py` (only for players with `sharp="1"`). They once lived in `v2/<name>/` (the site caches pictures for 7 days, so changed pictures need a new path)
  frames for phones, `poster.jpg` the still picture shown before the live portrait loads.
  Made with `python generate.py fotos/<name>.jpg --name <name>` and then `tools/gallery_assets.sh <name> "<alt text>"`.
- `mimik/` clips made with the video mode (`driver7x7/animate.py`), the driver clip is shown in the corner. What works: a frontal, clean face (no beard, not turned), the painting cut to head and shoulders first, `--max-yaw 11 --max-pitch 9` against wobbling hair, `--exp-gain 1.7` for a full wink.
- All paintings are in the public domain, the driver clips are under the Mixkit Stock Video Free License.
  Sources: `QUELLEN.html`.
- v4 (2026-12-12): stronger turn and gaze. Rendered with `--yaw 16 --pitch 9 --pitch-up 7 --eye-x 14 --eye-y 9 --eyes old --no-body` (before: 12 / 7 / 6 / 9 / 6) and exported with `SMOOTH=4` (smoother motion map: without it a 16° turn shows fine waves on cracks and streaks at the head edge). `--yaw 20 --eye-x 16` was too much (blobs at the temple, squashed iris). `frau_rot` keeps the older render (its large painted irises smear with more eye travel). Export: `ARGS="--no-body --yaw 16 --pitch 9 --pitch-up 7 --eye-x 14 --eye-y 9" WORK=work3 EYES=old V=v4 SMOOTH=4 [ZOOM=…] tools/gallery_assets.sh <name> "<alt>"`.
