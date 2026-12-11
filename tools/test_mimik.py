#!/usr/bin/env python3
"""Test of «Mimik» (more faces than the smile) and of the video a portrait plays on a trigger. No AI models needed.

Makes two fake exports (whole photo and square) with two extra faces and a tiny video, then checks: the export files and
pages, the editor's API (save, attach a video), the public link, the ZIP, and in a real browser the player
(tools/test_mimik.js: data-lp-mimik, face, mimik(), data-lp-video, video-on, the place of the video).

    python tools/test_mimik.py [photo.jpg] [--no-browser]
"""
import functools
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop("RUNPOD_API_KEY", None)  # never rent a GPU in a test
import edit  # noqa: E402
from lookingportrait.export import EXPRESSIONS, expressions, write_pages  # noqa: E402

bad = 0


def check(ok, name, info=""):
    global bad
    print(f"{'ok  ' if ok else 'FAIL'} {name}  {info}")
    bad += not ok


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tmp = Path(tempfile.mkdtemp(prefix="lp-mimik-"))
    photo = Path(args[0]) if args else tmp / "photo.png"
    if not args:  # the web site's demo photo
        from PIL import Image
        Image.open(ROOT / "site" / "demo" / "v3" / "hero-poster.webp").convert("RGB").save(photo)
    dist = tmp / "dist"
    for name, full in (("fmimik", True), ("fmimik-sq", False)):
        subprocess.run([sys.executable, str(ROOT / "tools" / "fake_export.py"), str(photo), "--mimik", "--name", name, "--out", str(dist),
                        *(["--full"] if full else [])], check=True, cwd=tmp, stdout=subprocess.DEVNULL)
    d = dist / "fmimik"
    man = json.loads((d / "manifest.json").read_text())

    # --- names
    check(expressions("zwinkern, brauen quatsch") == ["brauen", "zwinkern"] and expressions("alle") == list(EXPRESSIONS) and expressions("") == [],
          "names of the faces: known ones only, fixed order, «alle»")

    # --- export
    f = man.get("mimik") or {}
    check(list(f) == ["brauen", "zwinkern"] and all((d / f[k][p]).is_file() for k in f for p in ("img", "flow")), "export: two faces, each with pictures and motion")
    check(f["zwinkern"].get("once") == 650 and "once" not in f["brauen"] and float(f["brauen"]["flow-max"]) >= 0, "export: the wink is a short gesture, eyebrows stay")
    index, alone, embed = ((d / x).read_text() for x in ("index.html", "standalone.html", "embed.html"))
    check("mimik='{" in index and "fmimik-x-brauen.webp" in index and 'video="fmimik-video.mp4"' in index, "index.html: tag names the faces and the video")
    tag_alone = alone[alone.index("<looking-portrait"):alone.index("</looking-portrait>")]
    check("mimik=" not in tag_alone and " video=" not in tag_alone, "standalone.html: stays small (no extra faces, no video)")
    check("IMAGE-URL/fmimik-x-zwinkern-flow.webp" in embed and 'video="IMAGE-URL/fmimik-video.mp4"' in embed and "fmimik-video.mp4" in embed.split("-->")[0],
          "embed.html: names the files of the faces and the video")
    sq = json.loads((dist / "fmimik-sq" / "manifest.json").read_text())
    c = sq.get("crop") or []
    check(len(c) == 4 and 0 < c[2] < 1.5 and "crop" not in man, "square portrait: the place of the square in the photo is stored", str(c))
    check('video-box="' in (dist / "fmimik-sq" / "index.html").read_text() and "video-box" not in index, "square portrait: the tag says where the video lies")
    gone = {k: v for k, v in man.items() if k != "video"}
    gone["mimik"] = {"brauen": dict(f["brauen"], img="weg.webp")}
    write_pages(d, gone)
    check("mimik='" not in (d / "index.html").read_text() and ' video="' not in (d / "index.html").read_text(), "face named but file missing -> plain tag")
    write_pages(d, man)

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

    def req(path, data=None, method=None, headers=None):
        r = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, method=method,
                                   headers={"Content-Type": "application/json", "Origin": base, **(headers or {})})
        try:
            with urllib.request.urlopen(r) as x:
                return x.status, x.headers, x.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    st, _, raw = req("/api/heads/fmimik/manifest", {"player": {"face": "zwinkern", "video-on": "hover", "video-sound": "1", "react": "tap:zwinkern idle:video", "evil": 1},
                                                    "next_render": {"expressions": "alle", "evil": 1}}, "POST")
    saved = json.loads(raw) if st == 200 else {}
    check(saved.get("player") == {"face": "zwinkern", "video-on": "hover", "video-sound": "1", "react": "tap:zwinkern idle:video"}, "save: face, video-on, video-sound, react are kept", str(saved.get("player")))
    check(saved.get("next_render") == {"expressions": "alle"}, "save: the next render makes the faces")
    check('face="zwinkern"' in (d / "index.html").read_text() and 'video-on="hover"' in (d / "index.html").read_text() and 'react="tap:zwinkern idle:video"' in (d / "index.html").read_text(), "saved values are in index.html")
    st, _, raw = req("/api/heads/fmimik/share", {}, "POST")
    url = json.loads(raw)["url"]
    path = url[url.index("/p/"):]
    st, _, raw = req(path + "manifest.json")
    pub = json.loads(raw)
    check(st == 200 and list(pub.get("mimik") or {}) == ["brauen", "zwinkern"] and pub.get("video", {}).get("file") == "fmimik-video.mp4" and "settings" not in pub,
          "public link: manifest has the faces and the video, nothing private")
    st, h, raw = req(path + "fmimik-x-brauen-flow.webp")
    check(st == 200 and h["Content-Type"] == "image/webp" and raw[:4] == b"RIFF", "public link: serves the pictures of a face")
    size = (d / "fmimik-video.mp4").stat().st_size
    st, h, raw = req(path + "fmimik-video.mp4", headers={"Range": "bytes=0-99"})
    check(st == 206 and h["Content-Type"] == "video/mp4" and len(raw) == 100 and h["Content-Range"] == f"bytes 0-99/{size}",
          "public link: serves the video in parts (Safari needs that)", f"{st} {h.get('Content-Range')}")
    st, _, raw = req(path + "fmimik-video.mp4")
    check(st == 200 and len(raw) == size, "public link: serves the whole video")
    st, _, raw = req(path + "fmimik.zip")
    names = zipfile.ZipFile(io.BytesIO(raw)).namelist() if st == 200 else []
    check({"fmimik/fmimik-x-zwinkern.webp", "fmimik/fmimik-video.mp4"} <= set(names), "ZIP: faces and video inside")
    st, _, raw = req("/api/heads/fmimik/video", {"series": ""}, "POST")
    check(st == 200 and "video" not in json.loads(raw) and not (d / "fmimik-video.mp4").exists(), "video taken away: file and entry are gone")
    check(req(path + "fmimik-video.mp4")[0] == 404, "public link: the video is gone too")
    st, _, _ = req("/api/heads/fmimik/video", {"series": "gibt-es-nicht"}, "POST")
    check(st == 404, "a video that does not exist cannot be attached")

    if "--no-browser" not in sys.argv:
        write_pages(d, man)  # with the video again (the file is gone: make it once more)
        subprocess.run([sys.executable, str(ROOT / "tools" / "fake_export.py"), str(photo), "--mimik", "--name", "fmimik", "--out", str(dist), "--full"],
                       check=True, cwd=tmp, stdout=subprocess.DEVNULL)
        for n in ("fmimik", "fmimik-sq"):
            (dist / n / "test.html").write_text(PAGE)
        web = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(dist)))
        threading.Thread(target=web.serve_forever, daemon=True).start()
        r = subprocess.run(["node", str(ROOT / "tools" / "test_mimik.js"), f"http://127.0.0.1:{web.server_port}"])
        bad_browser = r.returncode != 0
    else:
        bad_browser = False
    print("\nFEHLER" if bad or bad_browser else "\nAlles gut")
    sys.exit(1 if bad or bad_browser else 0)


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0">
<looking-portrait manifest="manifest.json" style="width:480px" ease="1" fade-ms="40" range="1" blink-every="0"></looking-portrait>
<p style="position:fixed;left:10px;bottom:10px;display:flex;gap:10px">
<button id="buy" data-look-here>Kaufen</button><button id="brow" data-lp-mimik="brauen">Brauen</button>
<button id="wink" data-lp-mimik="zwinkern">Zwinkern</button><button id="vid" data-lp-video>Video</button><button id="vidh" data-lp-video="hover">Video hover</button></p>
<script src="looking-portrait.js"></script>"""

if __name__ == "__main__":
    main()
