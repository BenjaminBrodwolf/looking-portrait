#!/usr/bin/env python3
"""Test of the public demo links (lookingportrait/share.py + edit.py): create, open without login, only the
export's images, CORS, link preview picture, ZIP with guide, switch off, accounts see only their own links.
Runs the real edit.py handler on a temporary folder with a fake export (no AI models needed).

    python tools/fake_export.py photo.jpg --out dist-test      # once
    python tools/test_share.py [dist-test/fake]
"""
import io
import json
import shutil
import sys
import tempfile
import threading
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import edit  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from test_accounts import PW, Client, check  # noqa: E402
import test_accounts  # noqa: E402


def main():
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "dist-test/fake")
    if not (src / "manifest.json").is_file():
        raise SystemExit(f"Kein Export in {src}. Zuerst: python tools/fake_export.py foto.jpg --out dist-test")
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    shutil.copytree(src, data / "dist" / "kopf")
    (data / "dist" / "kopf" / "kopf-mask.png").write_bytes(b"\x89PNG secret")
    auth = edit.Auth(PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    edit.PUBLIC_URL = ""
    edit.JOBS = Jobs(None, None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    man = json.loads((src / "manifest.json").read_text())

    anon = Client(base)
    check(anon.req("GET", "/api/heads/kopf/share")[0] == 401, "ohne Login: Link-API gesperrt")
    ben = Client(base)
    check(ben.req("POST", "/login", form={"password": PW})[0] == 303, "Admin-Login")
    code, d = ben.json("GET", "/api/heads/kopf/share")
    check(code == 200 and d["url"] is None, "noch kein Link")
    code, d = ben.json("POST", "/api/heads/kopf/share")
    url = d["url"]
    check(code == 200 and url.startswith(base + "/p/") and url.endswith("/"), "Link erstellt")
    check(ben.json("POST", "/api/heads/kopf/share")[1]["url"] == url, "zweimal erstellen: gleicher Link")
    p = url[len(base):]

    code, page, _ = anon.req("GET", p)
    check(code == 200 and 'manifest="manifest.json"' in page and "looking-portrait.js" in page, "Demo-Seite ohne Login")
    check(f'og:image" content="{url}vorschau.jpg"' in page and "lookingportrait.com" in page, "Vorschaubild + Link zu lookingportrait.com")
    check(f'{url}manifest.json' in page, "2-Zeilen-Code mit eigenem Link")
    check(anon.req("GET", p.rstrip("/"))[0] == 303, "ohne / am Ende: weiterleiten")
    code, text, h = anon.req("GET", p + "manifest.json")
    pm = json.loads(text)
    check(code == 200 and h["Access-Control-Allow-Origin"] == "*", "manifest.json mit CORS")
    check("settings" not in pm and "foto" not in text and pm["sprite"] == man["sprite"], "manifest ohne Foto-Pfad")
    code, _, h = anon.req("GET", p + man["sprite"])
    check(code == 200 and h["Content-Type"] == "image/webp" and h["Access-Control-Allow-Origin"] == "*", "Sprite mit CORS")
    code, js, _ = anon.req("GET", p + "looking-portrait.js")
    check(code == 200 and "sharedGL" in js, "neuestes Script")
    for f in ("kopf-mask.png", "index.html", "../kopf/manifest.json", "%2e%2e/manifest.json", ".shares.json"):
        check(anon.req("GET", p + f)[0] == 404, f"nicht öffentlich: {f}")
    check(anon.req("GET", "/p/AAAAAAAAAAAAAAAA/")[0] == 404, "falscher Link: 404")
    check(anon.req("GET", "/dist/kopf/manifest.json")[0] in (302, 303, 401), "Editor-Dateien bleiben gesperrt")
    r = anon.op.open(base + p + "vorschau.jpg")
    img = r.read()
    check(r.status == 200 and img[:3] == b"\xff\xd8\xff", "Vorschaubild (JPEG)")
    from PIL import Image
    check(Image.open(io.BytesIO(img)).size == (1200, 630), "Vorschaubild 1200×630")
    z = zipfile.ZipFile(io.BytesIO(anon.op.open(base + p + "kopf.zip").read()))
    names = z.namelist()
    check("kopf/ANLEITUNG.html" in names and "kopf/manifest.json" in names and "kopf/looking-portrait.js" in names, "ZIP mit Anleitung")
    check(url + "manifest.json" in z.read("kopf/ANLEITUNG.html").decode(), "Anleitung im ZIP mit eigenem Link")
    check(not any(n.split("/")[-1].startswith(".") for n in names), "ZIP ohne versteckte Dateien")
    code, g, _ = anon.req("GET", "/anleitung")
    check(code == 200 and "WordPress" in g and "Squarespace" in g and "Wix" in g, "Anleitung öffentlich")

    # other accounts: no access to Ben's link API, Ben's link still works for everybody
    code, inv = ben.json("POST", "/api/accounts", {"email": "anna@example.ch", "name": "Anna"})
    anna = Client(base)
    tok = inv["link"].split("t=", 1)[1]
    anna.req("POST", "/login/link", form={"t": tok}, origin=False)
    check(anna.req("POST", "/api/heads/kopf/share")[0] == 404, "Anna kann für Bens Kopf keinen Link machen")
    check(anna.req("DELETE", "/api/heads/kopf/share")[0] == 404, "Anna kann Bens Link nicht ausschalten")
    test_accounts.make_head(data / "users" / inv["id"] / "dist", "anna-kopf")
    code, d2 = anna.json("POST", "/api/heads/anna-kopf/share")
    check(code == 200 and d2["url"] != url and anon.req("GET", d2["url"][len(base):])[0] == 200, "Anna hat ihren eigenen Link")

    code, d = ben.json("DELETE", "/api/heads/kopf/share")
    check(code == 200 and d["removed"], "Link ausschalten")
    check(anon.req("GET", p)[0] == 404, "ausgeschaltet: 404")
    print(f"\nAlle {test_accounts.ok_count} Prüfungen ok.")


if __name__ == "__main__":
    main()
