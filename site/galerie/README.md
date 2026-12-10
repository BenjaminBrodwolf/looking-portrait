Gallery on the landing page (rooms «Alte Meister» and «Mimik»).

- `<name>/` one painting: sprite + flow + smile + smile-flow + manifest.json (600 px frames), `s/` the same with 420 px. Current files live in `v3/<name>/`, made small by `tools/sprite_slim.py` (only for players with `sharp="1"`). They once lived in `v2/<name>/` (the site caches pictures for 7 days, so changed pictures need a new path)
  frames for phones, `poster.jpg` the still picture shown before the live portrait loads.
  Made with `python generate.py fotos/<name>.jpg --name <name>` and then `tools/gallery_assets.sh <name> "<alt text>"`.
- `mimik/` clips made with the video mode (`driver7x7/animate.py`), the driver clip is shown in the corner. What works: a frontal, clean face (no beard, not turned), the painting cut to head and shoulders first, `--max-yaw 11 --max-pitch 9` against wobbling hair, `--exp-gain 1.7` for a full wink.
- All paintings are in the public domain, the driver clips are under the Mixkit Stock Video Free License.
  Sources: `QUELLEN.html`.
