#!/usr/bin/env python3
"""Test of the 3D variant in the editor (lookingportrait/api3d.py + edit.py), with a fake builder (no AI models):
make from an upload, list, save the feel, ZIP, single-file page, delete, friends see only their own, old pages still work.

    python tools/test_3d.py
"""
import io
import json
import sys
import tempfile
import time
import urllib.parse
import threading
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import edit  # noqa: E402
import fake_export3d  # noqa: E402
from lookingportrait import api3d  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from test_accounts import PW, Client, check  # noqa: E402
import test_accounts  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def main():
    data = Path(tempfile.mkdtemp()) / "data"
    data.mkdir()
    auth = edit.Auth(PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    edit.PUBLIC_URL = ""
    edit.JOBS = Jobs(None, None)
    real_init = api3d.Api3D.__init__
    api3d.Api3D.__init__ = lambda self, space, builder=None: real_init(self, space, fake_export3d.build)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    anon = Client(base)
    check(anon.req("GET", "/api/3d")[0] == 401, "ohne Login: 3D-API gesperrt")
    ben = Client(base)
    check(ben.req("POST", "/login", form={"password": PW})[0] == 303, "Admin-Login")
    code, d = ben.json("GET", "/api/3d")
    check(code == 200 and d == {"heads": [], "photos": [], "jobs": {}}, "am Anfang leer")
    check(ben.req("GET", "/web/3d.html")[0] == 200, "Seite 3d.html kommt")
    check('href="3d.html"' in ben.req("GET", "/web/editor.html")[1], "Editor hat den Link «3D-Modell»")

    check(ben.req("POST", "/api/3d?name=Kopf%20Eins", body=b"kein bild")[0] == 400, "kein Bild: abgelehnt")
    check(ben.req("POST", "/api/3d?name=", body=PNG)[0] == 400, "kein Name: abgelehnt")
    code, m = ben.json("POST", "/api/3d?name=Kopf%20Eins&alt=Hallo", body=PNG)
    check(code == 200 and m["name"] == "kopf-eins" and m["kind"] == "3d" and m["alt"] == "Hallo", "3D-Modell aus Upload gebaut")
    d3 = data / "dist3d" / "kopf-eins"
    check(all((d3 / f).is_file() for f in ("head3d.json", "index.html", "standalone.html", "looking-portrait-3d.js", "foto.png")), "Ordner hat alle Dateien")
    check(not (data / "dist" / "kopf-eins").exists(), "normale Köpfe (dist/) bleiben unberührt")
    check([h["name"] for h in ben.json("GET", "/api/3d")[1]["heads"]] == ["kopf-eins"], "in der Liste")
    check(ben.req("GET", "/dist3d/kopf-eins/head3d.json")[0] == 200, "Dateien werden ausgeliefert")
    check(ben.req("GET", "/dist3d/../.editor-secret")[0] == 404, "kein Weg aus dem Ordner")
    alone = (d3 / "standalone.html").read_text()
    check("data:image/webp;base64," in alone and "customElements.define" in alone, "standalone.html hat alles drin")

    code, m = ben.json("POST", "/api/3d/kopf-eins/player", body={"yaw": 99, "ease": 0.1, "mode": "orbit", "boese": 1})
    check(code == 200 and m["player"]["yaw"] == 45 and m["player"]["ease"] == 0.1 and m["player"]["mode"] == "orbit"
          and "boese" not in m["player"] and m["player"]["pitch"] == 12, "Gefühl speichern: begrenzt, Unbekanntes weg, Rest bleibt")
    check(ben.req("POST", "/api/3d/gibtsnicht/player", body=b"{}")[0] == 404, "unbekannter Kopf: 404")

    with ben.op.open(base + "/api/3d/kopf-eins/zip") as res:
        names = zipfile.ZipFile(io.BytesIO(res.read())).namelist()
    check("kopf-eins/head3d.json" in names and "kopf-eins/LIESMICH.txt" in names and "kopf-eins/looking-portrait-3d.js" in names
          and not any("foto." in n for n in names), "ZIP: alles zum Einbauen, ohne das Original-Foto")

    # a friend has an own folder
    code, inv = ben.json("POST", "/api/accounts", {"email": "anna@example.ch", "name": "Anna", "send": False})
    tok = urllib.parse.parse_qs(urllib.parse.urlparse(inv["link"]).query)["t"][0]
    anna = Client(base)
    check(anna.req("POST", "/login/link", form={"t": tok})[0] == 303, "Freundin meldet sich an")
    check(anna.json("GET", "/api/3d")[1]["heads"] == [], "Freundin sieht die 3D-Köpfe vom Admin nicht")
    check(anna.req("GET", "/dist3d/kopf-eins/head3d.json")[0] == 404, "… und kommt nicht an die Dateien")
    code, m = anna.json("POST", "/api/3d?name=mein", PNG)
    check(code == 200 and [h["name"] for h in anna.json("GET", "/api/3d")[1]["heads"]] == ["mein"], "Freundin baut ihr eigenes 3D-Modell")
    check([h["name"] for h in ben.json("GET", "/api/3d")[1]["heads"]] == ["kopf-eins"], "Admin sieht nur seine")

    # variant A: key models from uploaded video clips, built in the background
    MP4 = b"\x00\x00\x00\x18ftypmp42" + b"0" * 32
    check(ben.req("POST", "/api/3d/clip?name=keys&part=0", body=b"kein video")[0] == 400, "Clip: kein Video abgelehnt")
    check(ben.req("POST", "/api/3d?name=keys&video=1")[0] == 400, "Variante A ohne Clip: abgelehnt")
    check(ben.req("POST", "/api/3d/clip?name=keys&part=0", body=MP4)[0] == 200 and ben.req("POST", "/api/3d/clip?name=keys&part=1", body=MP4)[0] == 200, "2 Clips hochgeladen")
    check(ben.req("POST", "/api/3d/clip?name=keys&part=9", body=MP4)[0] == 400, "zu viele Clips: abgelehnt")
    check(ben.json("POST", "/api/3d?name=keys&video=1")[1] == {"building": True}, "Variante A startet im Hintergrund")
    for _ in range(50):
        time.sleep(0.1)
        code, d = ben.json("GET", "/api/3d")
        if not d["jobs"]:
            break
    k = next((h for h in d["heads"] if h["name"] == "keys"), None)
    check(k and len(k["keys"]) == 3 and k["rest"] == 1 and not (data / "dist3d" / ".clips" / "keys").exists(), "Variante A fertig: 3 Stütz-Modelle, Clips aufgeräumt")
    check(ben.req("DELETE", "/api/3d/keys")[0] == 200, "Variante A löschen")
    code, m = ben.json("POST", "/api/3d/kopf-eins/player", {"eyes": 5, "camera": 2, "perspective": 0.1})
    check(m["player"]["eyes"] == 2 and m["player"]["camera"] == 2 and m["player"]["perspective"] == 0.5, "neue Regler: Augen, Kamera, Kamera nah")

    check(ben.req("DELETE", "/api/3d/kopf-eins")[0] == 200 and not d3.exists(), "löschen")
    check(ben.json("GET", "/api/3d")[1]["heads"] == [], "Liste wieder leer")
    check(ben.req("GET", "/api/heads")[0] == 200, "alte API /api/heads geht weiter")
    srv.shutdown()
    print(f"\nAlle {test_accounts.ok_count} Prüfungen ok.")


if __name__ == "__main__":
    main()
