#!/usr/bin/env python3
"""Test of the light editor (web/einfach.html) and its server parts in edit.py: who lands where, «Profi-Modus»,
photo check, free names, link + code, «fertig» e-mail, and the whole page in a real browser (tools/test_einfach.js).
Runs the real edit.py handler on a temporary folder. The renders are fakes that copy a ready export. No models needed.

    python tools/test_einfach.py            (needs: pip install opencv-python-headless pillow; node + playwright for the browser part)
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ["SMTP_HOST"] = "test"  # Mail keeps the messages in a list
os.environ["SMTP_USER"] = "hello@lookingportrait.com"
os.environ.pop("RUNPOD_API_KEY", None)  # never rent a GPU in a test
import edit  # noqa: E402
import driver7x7.editor_api as dapi  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from lookingportrait import photocheck  # noqa: E402
from test_accounts import Client, check  # noqa: E402

PW = "geheim-geheim-123"
TEMPLATE = ROOT / "site" / "demo" / "v3"  # a real export (the web site's hero)

# stands in for generate.py: «renders» by copying the ready export, with a little progress
FAKE_RENDER = r'''
import json, shutil, sys, time
from pathlib import Path
a = sys.argv[1:]
tpl = Path(a[a.index("--tpl") + 1]) if "--tpl" in a else None
if "--from" in a:
    man = Path(a[a.index("--from") + 1]); d = man.parent; m = json.loads(man.read_text())
    m.setdefault("settings", {}).update(m.pop("next_render", None) or {})
    m["settings"]["mask"] = bool(m.get("mask"))
    m["rerendered"] = m.get("rerendered", 0) + 1
else:
    photo, name, out = Path(a[0]), a[a.index("--name") + 1], Path(a[a.index("--out") + 1])
    if b"FAIL" in photo.read_bytes()[-16:]:
        print("Kein Gesicht gefunden."); sys.exit(2)
    d = out / name
    shutil.copytree(TEMPLATE, d, dirs_exist_ok=True)
    m = json.loads((d / "manifest.json").read_text())
    m.pop("player", None)
    m.update(name=name, settings={**(m.get("settings") or {}), "photo": str(photo), "full": "--full" in a})
    # a new portrait is asked with its faces (edit.py new_head). «mein-foto» (the browser test) stands for a
    # portrait from before that: it gets them later, with the button «Mimik dazu erstellen»
    if "--expressions" in a and a[a.index("--expressions") + 1] not in ("", "none") and name != "mein-foto":
        m["settings"]["expressions"] = a[a.index("--expressions") + 1]
if m["settings"].get("expressions"):  # more faces: here copies of the smile
    ex = m["extras"]
    m["mimik"] = {}
    for k in ("brauen", "zwinkern", "skeptisch"):
        shutil.copy(d / ex["smile"], d / f"{d.name}-x-{k}.webp"); shutil.copy(d / ex["smile-flow"], d / f"{d.name}-x-{k}-flow.webp")
        m["mimik"][k] = {"img": f"{d.name}-x-{k}.webp", "flow": f"{d.name}-x-{k}-flow.webp", "flow-max": ex["smile-flow-max"], "in": 300, "out": 500}
for i in range(4):
    print(f"[{i + 1}/4] bild", flush=True); time.sleep(0.5)
m["render"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "where": "server", "seconds": 2}
(d / "manifest.json").write_text(json.dumps(m))
'''.replace("TEMPLATE", repr(str(TEMPLATE)))

# stands in for driver7x7/video_job.py: writes a tiny «video», poster and settings
FAKE_VIDEO = r'''
import json, sys, time
from pathlib import Path
a = sys.argv[1:]
g = lambda k: a[a.index(k) + 1]
d = Path(g("--series-dir")) / "video"; d.mkdir(parents=True, exist_ok=True)
time.sleep(1.5)
(d / "portrait.mp4").write_bytes(Path(g("--video")).read_bytes()[:200000])
(d / "poster.jpg").write_bytes(b"\xff\xd8\xff\xd9")
(d / "settings.json").write_text(json.dumps({"mode": "video", "photo": Path(g("--photo")).stem, "video": Path(g("--video")).stem,
                                             "file": "portrait.mp4", "out_seconds": float(g("--seconds")), "out_fps": 25,
                                             "back": float(g("--back")) if "--back" in a else 0}))
'''


def jpeg(path: Path, tail=b""):
    import cv2
    import numpy as np
    img = cv2.imread(str(TEMPLATE / "hero-poster.webp"))  # a real face: where the face model is installed, the photo check runs
    if img is None:
        img = np.full((300, 400, 3), (190, 160, 200), np.uint8)
        cv2.circle(img, (260, 150), 70, (190, 200, 240), -1)
    else:
        img = cv2.resize(img, (900, 600), interpolation=cv2.INTER_AREA)
    path.write_bytes(cv2.imencode(".jpg", img)[1].tobytes() + tail)
    return path


def wait_jobs(c, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        jobs = c.json("GET", "/api/jobs")[1]["jobs"]
        if not any(j["state"] in ("queued", "running") for j in jobs):
            return jobs
        time.sleep(0.3)
    raise SystemExit("FEHLER: Rechnung wird nicht fertig")


def main():
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    data.mkdir()
    fake = tmp / "fake_render.py"
    fake.write_text(FAKE_RENDER)
    fakev = tmp / "fake_video.py"
    fakev.write_text(FAKE_VIDEO)
    edit.SCRIPTS = {"cpu": str(fake), "gpu": str(fake)}
    dapi.VIDEO_SCRIPT = str(fakev)
    auth = edit.Auth(PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    mails = edit.ACCOUNTS.mail.sent

    def job_end(t, secs, usd):  # as in edit.main()
        edit.ACCOUNTS.record(t.owner, t.label, t.device, secs, usd)
        if t.owner != edit.ADMIN and t.page == "editor" and t.state == "done" and t.head:
            edit.ACCOUNTS.send_ready(t.owner, t.head, edit.PUBLIC_URL)

    edit.JOBS = Jobs(None, None, on_end=job_end)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    edit.PUBLIC_URL = base

    # ---- who lands where
    ben = Client(base)
    check(ben.req("POST", "/login", form={"password": PW})[0] == 303, "Admin-Login")
    code, _, h = ben.req("GET", "/")
    check(code == 303 and h["Location"] == "/web/editor.html", "Admin landet im grossen Editor")
    check(ben.json("GET", "/api/me")[1]["pro"] is True, "Admin hat Profi-Modus")
    inv = ben.json("POST", "/api/accounts", {"email": "anna@example.ch", "name": "Anna", "lang": "de"})[1]
    anna = Client(base)
    tok = inv["link"].split("t=")[1]
    check(anna.req("POST", "/login/link", form={"t": tok})[0] == 303, "Freundin meldet sich an")
    code, _, h = anna.req("GET", "/")
    check(code == 303 and h["Location"] == "/web/einfach.html", "Freundin landet im leichten Editor")
    me = anna.json("GET", "/api/me")[1]
    check(me["pro"] is False and me["mail"] is True, "Freundin: kein Profi-Modus, E-Mail möglich")
    for page in ("editor.html", "driver.html", "3d.html"):
        code, _, h = anna.req("GET", "/web/" + page)
        check(code == 303 and h["Location"] == "/web/einfach.html", f"ohne Profi-Modus: {page} führt zum leichten Editor")
    check(anna.req("GET", "/web/einfach.html")[0] == 200, "leichter Editor lädt")
    check(ben.req("GET", "/web/einfach.html")[0] == 200, "Admin kann den leichten Editor auch öffnen")
    code, lst = ben.json("POST", f"/api/accounts/{inv['id']}", {"pro": True})
    check(code == 200 and lst["users"][0]["pro"] is True, "Admin schaltet Profi-Modus ein")
    check(anna.req("GET", "/web/editor.html")[0] == 200 and anna.json("GET", "/api/me")[1]["pro"] is True, "mit Profi-Modus: grosser Editor offen")
    code, _, h = anna.req("GET", "/")
    check(h["Location"] == "/web/editor.html", "mit Profi-Modus: landet im grossen Editor")
    ben.json("POST", f"/api/accounts/{inv['id']}", {"pro": False})

    # ---- photo check
    code, r = anna.json("POST", "/api/photo-check", b"kein bild")
    check(code == 200 and set(r) >= {"checked", "ok", "problems", "tips"}, "Foto-Prüfung antwortet")
    if r["checked"]:
        check(r["ok"] is False and r["problems"], "Foto-Prüfung: kaputte Datei wird abgelehnt")
    m = {"face": [0, 0, 100, 120], "turn": 0.4, "eye_open": 0.05, "mouth_open": 0.3}
    check(len(photocheck.judge(m)) == 4, "Foto-Prüfung: 4 Tipps bei kleinem, gedrehtem Gesicht, Augen zu, Mund offen")
    check(photocheck.judge({"face": [0, 0, 400, 500], "turn": 0.05, "eye_open": 0.3, "mouth_open": 0.01}) == [], "Foto-Prüfung: gutes Foto, kein Tipp")

    # ---- new portrait: free name, device chosen by the server, e-mail when ready
    photo = jpeg(tmp / "Anna Müller.jpg").read_bytes()
    code, r = anna.json("POST", "/api/heads?name=anna-muller&auto=1&full=1&device=auto", photo)
    check(code == 200 and r["head"] == "anna-muller" and r["device"] == "cpu", "neues Portrait startet (Server, weil keine GPU)")
    code, r2 = anna.json("POST", "/api/heads?name=anna-muller&auto=1&full=0&device=auto", photo)
    check(r2["head"] == "anna-muller-2", "gleicher Name nochmal: wird anna-muller-2, nichts wird ersetzt")
    n = len(mails)
    wait_jobs(anna)
    heads = anna.json("GET", "/api/heads/info")[1]
    check([h["name"] for h in heads] == ["anna-muller", "anna-muller-2"] and heads[0]["poster"], "beide Portraits sind da, mit Bild für die Übersicht")
    ready = [m for m in mails[n:] if m["Subject"] == "Dein Portrait ist fertig"]
    check(len(ready) == 2 and ready[0]["To"] == "anna@example.ch" and "/web/einfach.html?head=anna-muller" in ready[0].get_body(("plain",)).get_content(),
          "E-Mail «Dein Portrait ist fertig» mit Link")
    check(ben.json("GET", "/api/heads")[1] == [], "Admin sieht die Portraits der Freundin nicht bei sich")
    code, _, h = anna.req("GET", "/?head=anna-muller")
    check(h["Location"] == "/web/einfach.html?head=anna-muller", "Link mit ?head= bleibt im leichten Editor")

    # ---- link + code
    code, s = anna.json("POST", "/api/heads/anna-muller/share")
    check(code == 200 and "/p/" in s["url"] and s["url"] + "manifest.json" in s["code"] and "<script" in s["code"], "Link erstellen gibt Link und 2 Zeilen Code")
    check(anna.json("GET", "/api/heads/anna-muller/share")[1] == s, "Link bleibt gleich")
    anna.req("DELETE", "/api/heads/anna-muller/share")
    check(anna.json("GET", "/api/heads/anna-muller/share")[1] == {"url": None, "code": None, "paid": True}, "Link ausgeschaltet")

    # ---- video extra: sample clips, device auto
    d = anna.json("GET", "/api/driver")[1]
    check([c["name"] for c in d["samples"]] == ["staunen-lachen", "staunen-zwinkern", "zwinkern"] and d["samples"][0]["label"] == "Staunen und lachen",
          "3 Vorlagen für das Video")
    check(anna.req("GET", "/driver-files/samples/zwinkern.mp4")[0] == 200, "Vorlage lässt sich laden")
    code, r = anna.json("POST", "/api/driver/run", {"mode": "video", "series": "anna-muller-zwinkern", "photo": "anna-muller",
                                                    "video": "zwinkern", "sample": True, "seconds": 5, "device": "auto"})
    check(code == 200 and r["device"] == "cpu", "Video mit Vorlage startet")
    code, r = anna.json("POST", "/api/driver/run", {"mode": "video", "series": "x", "photo": "anna-muller", "video": "zwinkern"})
    check(code == 404, "Vorlage ohne sample=true: nicht bei den eigenen Videos")
    wait_jobs(anna)
    d = anna.json("GET", "/api/driver")[1]
    v = next(s for s in d["series"] if s["name"] == "anna-muller-zwinkern")["video"]
    check(v and v["settings"]["photo"] == "anna-muller" and anna.req("GET", v["url"].split("?")[0])[0] == 200, "Video ist da und lässt sich laden")
    n_ready = sum(1 for m in mails if m["Subject"] == "Dein Portrait ist fertig")
    check(n_ready == 2, "für ein Video kommt keine «Portrait fertig»-Mail")

    # ---- the portrait plays its video on the web page; more faces than the smile
    code, m = anna.json("POST", "/api/heads/anna-muller/video", {"series": "anna-muller-zwinkern"})
    check(code == 200 and m["video"]["file"] == "anna-muller-video.mp4" and m["video"]["series"] == "anna-muller-zwinkern",
          "Video ans Portrait gehängt")
    check(anna.req("GET", "/dist/anna-muller/anna-muller-video.mp4")[0] == 200, "das Video liegt beim Portrait")
    check(anna.json("POST", "/api/heads/anna-muller-2/video", {"series": "anna-muller-zwinkern"})[0] == 404,
          "Video von einem anderen Foto: geht nicht")
    code, r = anna.json("POST", "/api/driver/run", {"mode": "video", "series": "anna-muller-staunen", "photo": "anna-muller",
                                                    "video": "staunen-lachen", "sample": True, "seconds": 5, "device": "auto", "back": 0.6})
    wait_jobs(anna)
    v = next(s for s in anna.json("GET", "/api/driver")[1]["series"] if s["name"] == "anna-muller-staunen")["video"]
    check(v["settings"].get("back") == 0.6, "Video mit sanftem Ende (zurück zum Foto) bestellt")
    code, m = anna.json("POST", "/api/heads/anna-muller/manifest", {"player": {**(m.get("player") or {}), "face": "zwinkern", "video-on": "hover"},
                                                                     "next_render": {"expressions": "alle"}})
    check(code == 200 and m["player"]["face"] == "zwinkern" and m["player"]["video-on"] == "hover" and m["next_render"] == {"expressions": "alle"},
          "Mimik und Video-Auslöser gespeichert")
    check(anna.json("POST", "/api/heads/anna-muller/render", {"preview": False, "device": "auto"})[0] == 200, "Mimik dazu erstellen: startet")
    wait_jobs(anna)
    m = json.loads(anna.req("GET", "/dist/anna-muller/manifest.json")[1])
    check(list(m.get("mimik") or {}) == ["brauen", "zwinkern", "skeptisch"] and m.get("video", {}).get("file") == "anna-muller-video.mp4",
          "nach dem Erstellen: 3 Mimiken da, das Video ist noch dran")
    code, m = anna.json("POST", "/api/heads/anna-muller/video", {"series": ""})
    check(code == 200 and "video" not in m and anna.req("GET", "/dist/anna-muller/anna-muller-video.mp4")[0] == 404, "Video wieder weg")

    # ---- a new portrait has the faces from the start; one made without them (as before) gets only them later
    check(list(json.loads(anna.req("GET", "/dist/anna-muller-2/manifest.json")[1]).get("mimik") or {}) == ["brauen", "zwinkern", "skeptisch"],
          "neues Portrait: die 3 Mimiken sind gleich dabei")
    code, r = ben.json("POST", "/api/heads?name=ohne-mimik&full=1&device=cpu&expressions=none", photo)
    wait_jobs(ben)
    m = json.loads(ben.req("GET", "/dist/ohne-mimik/manifest.json")[1])
    check(code == 200 and not m.get("mimik") and not m["settings"].get("expressions"), "neues Portrait mit expressions=none: keine Mimik")
    check(ben.req("DELETE", "/api/heads/ohne-mimik")[0] == 200, "und wieder weg (der grosse Editor im Browser-Test hat nur «chef»)")

    # ---- a failed render
    code, r = anna.json("POST", "/api/heads?name=kaputt&auto=1&device=auto", jpeg(tmp / "k.jpg", b"FAIL").read_bytes())
    jobs = wait_jobs(anna)
    check(next(j for j in jobs if j["head"] == "kaputt")["state"] == "error", "Foto ohne Gesicht: Rechnung endet mit Fehler")

    # ---- a portrait for the admin (the browser test of the full editor uses it)
    code, r = ben.json("POST", "/api/heads?name=Chef&full=1&device=cpu", photo)
    check(code == 200 and r["head"] == "chef", "Admin: neues Portrait im grossen Editor (Name wird passend gemacht)")
    wait_jobs(ben)

    print(f"\n{check.__globals__['ok_count']} Server-Prüfungen ok")

    # ---- the page in a real browser
    cookie = next(c.value for c in anna.jar if c.name == "lp_session")
    admin = next(c.value for c in ben.jar if c.name == "lp_session")
    if "--no-browser" in sys.argv:
        return
    r = subprocess.run(["node", str(ROOT / "tools" / "test_einfach.js"), base, cookie, admin, str(jpeg(tmp / "Mein Foto.jpg")), str(jpeg(tmp / "ohne.jpg", b"FAIL")),
                        *[a.split("=", 1)[1] for a in sys.argv if a.startswith("--shots=")]])
    if r.returncode:
        raise SystemExit("FEHLER im Browser-Test")


if __name__ == "__main__":
    main()
