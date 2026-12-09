#!/usr/bin/env python3
"""Test of body mode on the server side (no AI models needed): the export pages, the editor's API, the public demo
link and the ZIP carry the body model; the eye-white fix; heads without a body model stay exactly as before.

    python tools/fake_export.py photo.jpg --full --name fakebody --body --out dist-test   # once
    python tools/fake_export.py photo.jpg --full --out dist-test                          # once (head without body)
    python tools/test_body.py [dist-test]
"""
import io
import json
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import edit  # noqa: E402
from lookingportrait import body  # noqa: E402
from lookingportrait.export import BODY_SCRIPTS, write_pages  # noqa: E402

bad = 0


def check(ok, name, info=""):
    global bad
    print(f"{'ok  ' if ok else 'FAIL'} {name}  {info}")
    bad += not ok


def main():
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "dist-test")
    if not (src / "fakebody" / "body.json").is_file() or not (src / "fake" / "manifest.json").is_file():
        sys.exit(__doc__)
    tmp = Path(tempfile.mkdtemp(prefix="lp-body-"))
    for n in ("fakebody", "fake"):
        shutil.copytree(src / n, tmp / "dist" / n)
    d = tmp / "dist" / "fakebody"

    # --- export pages
    man = json.loads((d / "manifest.json").read_text())
    index, alone, embed = ((d / f).read_text() for f in ("index.html", "standalone.html", "embed.html"))
    check('body-src="body.json"' in index and 'body="1"' in index and "body-patch=" in index, "index.html: tag has the body model and body=1")
    check(all((d / f).is_file() for f in BODY_SCRIPTS), "the two extra scripts lie next to looking-portrait.js")
    check('body-src="data:application/json;base64,' in alone and "LookingPortraitBody" in alone and "looking-portrait-3d" in alone,
          "standalone.html: body model and code inside the one file")
    check('body-src="IMAGE-URL/body.json"' in embed and "body-person.webp" in embed, "embed.html: names the body files")
    plain = tmp / "dist" / "fake"
    pm = json.loads((plain / "manifest.json").read_text())
    write_pages(plain, pm)
    check("body" not in (plain / "index.html").read_text().replace("<body>", "").replace("</body>", "").replace("body{", "")
          and not any((plain / f).exists() for f in BODY_SCRIPTS), "head without body model: pages and folder as before")
    # a manifest that names a body model whose files are gone: no broken tag
    gone = dict(pm, body={"meta": "body.json", "patch": [0, 0, 1, 1], "files": []})
    write_pages(plain, gone)
    check("body-src" not in (plain / "index.html").read_text(), "body named but files missing -> plain head")
    write_pages(plain, pm)

    # --- eye white: the place of the iris gets the colour of the white, not of the skin around
    h, w = 40, 80
    yy, xx = np.mgrid[0:h, 0:w]
    opening = (((xx - 40) / 30.0) ** 2 + ((yy - 20) / 10.0) ** 2) < 1
    disc = ((xx - 40) ** 2 + (yy - 20) ** 2) < 9 ** 2
    crop = np.full((h, w, 3), (0.55, 0.40, 0.33), np.float32)          # skin
    crop[opening] = (0.86, 0.86, 0.88)                                 # white of the eye
    crop[disc & opening] = (0.25, 0.15, 0.08)                          # iris
    white = crop.copy()
    white[disc] = (0.45, 0.36, 0.33)                                   # what head3d's fill leaves: grey-brown
    masks = np.dstack([opening, disc, np.zeros((h, w))]).astype(np.float32)
    out = body._clean_white(np.hstack([white, crop, masks]), crop)[:, :w]
    mid = out[18:23, 36:45].mean((0, 1))
    check(mid.mean() > 0.62 and abs(float(mid[0] - mid[2])) < 0.06, "eye white: the place of the iris is white, not grey-brown", str(np.round(mid, 2)))
    check(np.allclose(out[~opening & ~disc], white[~opening & ~disc], atol=0.02) or float(np.abs(out - white)[yy < 5].max()) < 0.02,
          "eye white: the skin far from the eye is not touched")

    # --- the editor: save, public link, ZIP
    from lookingportrait.accounts import Accounts
    from lookingportrait.jobs import Jobs
    auth = edit.Auth(None, tmp / ".editor-secret")
    edit.ACCOUNTS = Accounts(tmp, auth.secret, None)
    edit.PUBLIC_URL = ""
    edit.JOBS = Jobs(None, None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(tmp, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def req(path, data=None, method=None):
        r = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, method=method,
                                   headers={"Content-Type": "application/json", "Origin": base})
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, f.headers, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    st, _, raw = req("/api/heads/fakebody/manifest", {"player": {"body": 0.6, "gaze": 1.5, "gaze-limit": 0.5, "evil": 1},
                                                      "next_render": {"body": True, "eyes": "browser", "evil": 1}}, "POST")
    saved = json.loads(raw) if st == 200 else {}
    check(st == 200 and saved.get("player") == {"body": 0.6, "gaze": 1.5, "gaze-limit": 0.5}, "save: body, gaze, gaze-limit are kept", str(saved.get("player")))
    check(saved.get("next_render") == {"body": True, "eyes": "browser"}, "save: next render with body model and browser gaze", str(saved.get("next_render")))
    check('body="0.6"' in (d / "index.html").read_text() and 'gaze-limit="0.5"' in (d / "index.html").read_text(), "saved values are in index.html")
    st, _, raw = req("/dist/fakebody/body.json")
    check(st == 200 and json.loads(raw)["person"] == "body-person.webp", "editor serves body.json")

    st, _, raw = req("/api/heads/fakebody/share", {}, "POST")
    url = json.loads(raw)["url"] if st == 200 else ""
    path = "/p/" + url.rstrip("/").split("/p/")[-1] + "/"
    st, _, raw = req(path + "manifest.json")
    pub = json.loads(raw) if st == 200 else {}
    check(pub.get("body", {}).get("meta") == "body.json" and pub.get("player", {}).get("body") == 0.6 and "settings" not in pub,
          "demo link: public manifest has the body model, no private values")
    types = {"body.json": "application/json", "body-maps.png": "image/png", "body-person.webp": "image/webp", "body-bg.webp": "image/webp"}
    for f, t in types.items():
        st, hd, raw = req(path + f)
        check(st == 200 and hd["Content-Type"].startswith(t) and hd["Access-Control-Allow-Origin"] == "*" and len(raw) > 50, f"demo link: {f}", f"{st} {hd['Content-Type']}")
    for f in BODY_SCRIPTS:
        st, hd, raw = req(path + f)
        check(st == 200 and hd["Content-Type"].startswith("text/javascript") and hd["Access-Control-Allow-Origin"] == "*", f"demo link: {f}")
    st, _, _ = req(path + "fakebody-mask.png")
    check(st == 404, "demo link: other files stay closed")
    st, _, raw = req(path + "fakebody.zip")
    names = set(zipfile.ZipFile(io.BytesIO(raw)).namelist()) if st == 200 else set()
    check({"fakebody/" + f for f in (*types, *BODY_SCRIPTS)} <= names, "ZIP has the body files and the two scripts")
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{bad} Prüfung(en) FEHLGESCHLAGEN" if bad else "\nAlle Prüfungen ok.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
