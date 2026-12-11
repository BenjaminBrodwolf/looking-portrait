Demo portrait for the landing page (#demo): the "hero" export with body mode (raster head 9x9,
body model, gaze in the browser). Files in v3/ are a copy of an editor export (manifest.json + all
files it names). The tag in site/index.html only points to v3/manifest.json.
New export -> put it in a NEW folder (v4/…), the server caches pictures for 7 days.

v4 (2026-12-11): the same photo and render settings, plus the 3 faces (brauen, zwinkern, skeptisch) and a
trigger video. manifest.json is the public part only (no settings/history) with Ben's player values from v3 and
`react` (near:smile show:zwinkern tap:video idle:brauen leave:skeptisch). See docs/mimik.md part 3.
