Demo portrait for the landing page (#demo): the "hero" export with body mode (raster head 9x9,
body model, gaze in the browser). Files in v3/ are a copy of an editor export (manifest.json + all
files it names). The tag in site/index.html only points to v3/manifest.json.
New export -> put it in a NEW folder (v4/…), the server caches pictures for 7 days.

v4 (2026-12-11): the same photo and render settings, plus the 3 faces (brauen, zwinkern, skeptisch) and a
trigger video. manifest.json is the public part only (no settings/history) with Ben's player values from v3 and
`react` (near:smile show:zwinkern tap:video idle:brauen leave:skeptisch). See docs/mimik.md part 3.

2026-12-12: new click video `hero-video-2.mp4` (driver7x7/samples/staunen-zwinkern.mp4, 0.3-4.9 s (4.4 s at 25 pictures/s), --exp-gain 0.8,
--back 0.6; Ben chose it from 4 variants). New file name + `manifest.json?v=2` in site/index.html, so no browser keeps the old one.

2026-12-12 (later): `hero-video-3.mp4` = the same clip rendered again after two fixes in driver7x7/animate.py: the lid now
closes over the pupil in a wink, and head and lips no longer tremble from picture to picture. `manifest.json?v=3`.

2026-12-14: the wink face (shown when the page loads) had the pupil on the closed lid, like the click video before. Fixed in
lookingportrait/render.py (expressions use `lid_motion`), the 81 wink pictures rendered again with the hero's settings
(`--full --grid 9 --yaw 11 --pitch 7 --pitch-up 6 --smile-open 0.3 --eyes browser --size 720 --expressions zwinkern`; the main
sprite came out byte-equal). New names `hero-x-zwinkern-2*.webp` + `manifest.json?v=4`.

2026-12-14 (sharper): `v5/` = the same render exported with 1080 px frames (`--size 1080`, all 5 faces, 4.3 MB each instead of
2 MB, 275 MB of pixels each instead of 122 MB). The raw frames are 1413 px wide, so this is real detail, not an upscale.
`site/index.html` picks the folder when the page starts: `v5/` when the head part gets 700 screen pixels or more (shown width
x 0.736 x devicePixelRatio) on a desktop computer with 8 GB or more and a GPU that takes a 9720 px picture; else `v4/`
(tablets, phones, small windows). Measured fine detail in the face against the photo: 1x screen 37 % -> 72 %, 2x screen
8 % -> 19 %. `v5/manifest.json` has the player values, the faces' timing and the click video of `v4/`.

2026-12-15: the switch to `v5/` is OFF by default (only with `?scharf=1` in the address). Measured on Ben's Chrome (Mac, 2x):
each 9720 px picture stopped the page for 0.35-0.5 s at the GPU upload, 5 times after loading. `v4/` uploads took about 0.03 s.

2026-12-15 (sharp, the way that works): `v6/` is the hero now. `v5/` (1080 px frames) is gone: on a real 2x screen it
brought fine detail from 6 % to only 12 % of the photo, for 2.3x the memory. The picture was soft for other reasons:
the body model kept the photo at 1600 px, and the head picture was scaled two more times on its way to the screen.
`v6/` = the 720 px sprites of `v4/` (same render) plus
- `hero-detail.webp`: the middle frame in the size it was rendered in (1413 px, 150 KB). The player adds its fine detail
  to every pose (attribute `detail`, `extras.detail` in manifest.json; `generate.py` writes it for every new export);
- a body model in the size of the photo (1920 px, was 1600).
The player draws the head in the size it has in the body model's photo, so it goes in pixel for pixel.
Measured in the test browser (fine detail in the face, the photo shown by the browser = 100 %): 2x screen 40 % -> 76 %,
1x screen 53 % -> 95 %. Phones, computers with 4 GB or less and browsers without a graphics card do not load the detail
picture (their canvas stays 720 px).
