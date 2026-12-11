#!/usr/bin/env python3
"""Test of the editor's accounts (lookingportrait/accounts.py + edit.py): invite, email link, own heads only,
GPU limit, usage per account, admin «view as». Runs the real edit.py handler on a temporary folder. No models needed.

    python tools/test_accounts.py
"""
import http.cookiejar
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["SMTP_HOST"] = "test"  # Mail keeps the messages in a list
os.environ["SMTP_USER"] = "hello@lookingportrait.com"
import edit  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402

PW = "geheim-geheim-123"
ok_count = 0


def check(cond, what):
    global ok_count
    if not cond:
        raise SystemExit(f"FEHLER: {what}")
    ok_count += 1
    print("ok  ", what)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)
        self.lang = "de-CH"  # the tests read the German texts; the server's default is English (None = send no language)

    def req(self, method, path, body=None, form=None, origin=True):
        data, headers = None, {}
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.lang:
            headers["Accept-Language"] = self.lang
        if origin and method != "GET":
            headers["Origin"] = self.base
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self.op.open(r) as res:
                return res.status, res.read().decode(errors="replace"), res.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace"), e.headers

    def json(self, method, path, body=None):
        code, text, _ = self.req(method, path, body)
        return code, (json.loads(text) if text.startswith(("{", "[")) else text)


def make_head(dist: Path, name: str):
    d = dist / name
    d.mkdir(parents=True, exist_ok=True)
    photo = d / "foto.jpg"
    photo.write_bytes(b"\xff\xd8\xff")
    (d / "manifest.json").write_text(json.dumps({"name": name, "settings": {"photo": str(photo)}}))


def main():
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    data.mkdir()
    make_head(data / "dist", "ben-kopf")
    auth = edit.Auth(PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    edit.PUBLIC_URL = ""
    edit.SIGNUP = False  # this test: accounts by invitation only (self sign-up: tools/test_billing.py)
    edit.JOBS = Jobs(None, None, on_end=lambda t, s, u: edit.ACCOUNTS.record(t.owner, t.label, t.device, s, u))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    mails = edit.ACCOUNTS.mail.sent

    # not logged in
    anon = Client(base)
    check(anon.req("GET", "/api/heads")[0] == 401, "ohne Login: 401")
    code, page, _ = anon.req("GET", "/login")
    check(code == 200 and "Link senden" in page and "Passwort" in page, "Login-Seite zeigt E-Mail und Passwort")

    # admin with the old password
    ben = Client(base)
    code, _, h = ben.req("POST", "/login", form={"password": PW})
    check(code == 303, "Admin-Login mit Passwort")
    code, heads = ben.json("GET", "/api/heads")
    check(heads == ["ben-kopf"], "Admin sieht seine Köpfe")
    code, me = ben.json("GET", "/api/me")
    check(me["admin"] is True, "Admin ist Admin")

    # invite (mail goes out) + link
    code, inv = ben.json("POST", "/api/accounts", {"email": "Anna@Example.ch", "name": "Anna", "gpu_limit_usd": 1})
    check(code == 200 and inv["sent"] and "/login/link?t=" in inv["link"], "Einladen: Link + E-Mail")
    check(len(mails) == 1 and mails[0]["To"] == "anna@example.ch" and inv["link"] in mails[0].get_body(("plain",)).get_content(), "Einladungs-Mail mit Link")
    code, dup = ben.json("POST", "/api/accounts", {"email": "anna@example.ch"})
    check(code == 400, "gleiche E-Mail zweimal: abgelehnt")
    code, bad = ben.json("POST", "/api/accounts", {"email": "kein-mail"})
    check(code == 400, "ungültige E-Mail: abgelehnt")

    anna = Client(base)
    path = inv["link"].split(base, 1)[1] if inv["link"].startswith(base) else urllib.parse.urlparse(inv["link"]).path + "?" + urllib.parse.urlparse(inv["link"]).query
    code, page, _ = anna.req("GET", path)
    check(code == 200 and "anna@example.ch" in page and "<button" in page, "Link öffnen: Seite mit Knopf (nicht verbraucht)")
    code, page, _ = anna.req("GET", path)
    check(code == 200, "Link öffnen zweimal (Mail-Scanner): immer noch gültig")
    tok = urllib.parse.parse_qs(urllib.parse.urlparse(inv["link"]).query)["t"][0]
    code, _, h = anna.req("POST", "/login/link", form={"t": tok}, origin=False)
    check(code == 303 and "lp_session=u-" in h.get("Set-Cookie", ""), "Anna meldet sich mit dem Link an")
    code, _, _ = Client(base).req("POST", "/login/link", form={"t": tok})
    check(code == 410, "Link ein zweites Mal: ungültig")

    # own heads only
    code, heads = anna.json("GET", "/api/heads")
    check(heads == [], "Anna sieht Bens Köpfe nicht")
    check(anna.req("GET", "/dist/ben-kopf/manifest.json")[0] == 404, "Anna kann Bens Dateien nicht laden")
    check(anna.req("GET", "/api/heads/ben-kopf/zip")[0] == 404, "Anna kann Bens ZIP nicht laden")
    uid = inv["id"]
    make_head(data / "users" / uid / "dist", "anna-kopf")
    code, heads = anna.json("GET", "/api/heads")
    check(heads == ["anna-kopf"], "Anna sieht ihren Kopf")
    code, heads = ben.json("GET", "/api/heads")
    check(heads == ["ben-kopf"], "Ben sieht Annas Kopf nicht in seiner Liste")
    code, me = anna.json("GET", "/api/me")
    check(me["admin"] is False and me["gpu"]["limit_usd"] == 1, "Anna: kein Admin, GPU-Grenze 1 USD")

    # admin-only things
    check(anna.req("GET", "/api/accounts")[0] == 403, "Anna: Konten-Liste verboten")
    check(anna.req("POST", "/api/accounts", {"email": "x@y.ch"})[0] == 403, "Anna: einladen verboten")
    check(anna.req("POST", "/api/settings", {"gpu_max": 3})[0] == 403, "Anna: GPU-Einstellungen verboten")
    check(anna.req("POST", "/api/gpu/off", {})[0] == 403, "Anna: GPU löschen verboten")
    check(anna.req("POST", "/api/view", {"id": uid})[0] == 403, "Anna: «Ansehen als» verboten")

    # GPU: limit and switch
    edit.ACCOUNTS.record(uid, "test", "gpu", 3600, 1.2)
    code, msg = anna.json("POST", "/api/heads/anna-kopf/render", {"device": "gpu"})
    check(code == 402 and "aufgebraucht" in msg, "GPU-Grenze erreicht: abgelehnt")
    code, _ = ben.json("POST", f"/api/accounts/{uid}", {"gpu": False})
    code, msg = anna.json("POST", "/api/heads/anna-kopf/render", {"device": "gpu"})
    check(code == 402 and "nicht freigeschaltet" in msg, "GPU ausgeschaltet: abgelehnt")
    code, msg = anna.json("POST", "/api/driver/run", {"series": "s", "photo": "p", "video": "v", "device": "gpu"})
    check(code in (402, 404), "Referenzvideo-Seite prüft auch (404 = Foto fehlt, vor der GPU-Prüfung)")

    # jobs: own only, usage recorded per account
    t_anna = edit.JOBS.add("a", ["-c", "print('hi')"], tmp / "w", script=sys.executable, owner=uid)  # never really runs: script path
    t_ben = edit.JOBS.add("b", ["-c", "print('hi')"], tmp / "w", script=sys.executable, owner="admin")
    time.sleep(1.5)
    code, d = anna.json("GET", "/api/jobs")
    check([j["id"] for j in d["jobs"]] == [t_anna.id] and "spent_usd" not in d["gpu"], "Anna sieht nur ihre Rechnung")
    code, d = ben.json("GET", "/api/jobs")
    check({j["id"] for j in d["jobs"]} >= {t_anna.id, t_ben.id}, "Ben sieht alle Rechnungen")
    check(any(j.get("owner_name") == "Anna" for j in d["jobs"]), "Ben sieht, wem eine Rechnung gehört")
    check(anna.req("GET", f"/api/jobs/{t_ben.id}")[0] == 404, "Anna: Protokoll von Ben verboten")
    check(anna.req("POST", f"/api/jobs/{t_ben.id}/stop", {})[0] == 403, "Anna: Bens Rechnung stoppen verboten")
    code, acc = ben.json("GET", "/api/accounts")
    a = next(u for u in acc["users"] if u["id"] == uid)
    check(a["month"]["jobs"] == 2 and a["heads"] == ["anna-kopf"], "Verbrauch pro Konto gezählt, Köpfe gezählt")

    # admin works in Anna's folder, then back
    code, _ = ben.json("POST", "/api/view", {"id": uid})
    code, heads = ben.json("GET", "/api/heads")
    check(heads == ["anna-kopf"], "Ben «als Anna»: sieht Annas Köpfe")
    code, me = ben.json("GET", "/api/me")
    check(me["viewing"]["email"] == "anna@example.ch", "Ben sieht den Hinweis «Konto von Anna»")
    code, _ = ben.json("POST", "/api/view", {"id": None})
    code, heads = ben.json("GET", "/api/heads")
    check(heads == ["ben-kopf"], "Ben zurück bei seinen Köpfen")

    # login by email later
    n = len(mails)
    code, page, _ = Client(base).req("POST", "/login/email", form={"email": "anna@example.ch"})
    check(code == 200 and len(mails) == n + 1, "Login-Link per E-Mail angefordert")
    link = re.search(r"/login/link\?t=\S+", mails[-1].get_body(("plain",)).get_content())[0]
    c2 = Client(base)
    tok2 = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)["t"][0]
    check(c2.req("POST", "/login/link", form={"t": tok2})[0] == 303, "Login mit dem E-Mail-Link")
    code, page2, _ = Client(base).req("POST", "/login/email", form={"email": "unbekannt@example.ch"})
    check(code == 200 and len(mails) == n + 1 and "Wenn" in page2, "Unbekannte E-Mail: gleiche Antwort, keine Mail")

    # lock = logged out at once
    ben.json("POST", f"/api/accounts/{uid}", {"active": False})
    check(anna.req("GET", "/api/heads")[0] == 401 and c2.req("GET", "/api/heads")[0] == 401, "Gesperrt: sofort abgemeldet")
    ben.json("POST", f"/api/accounts/{uid}", {"active": True})
    check(anna.req("GET", "/api/heads")[0] == 401, "Entsperrt: alte Anmeldung bleibt ungültig")
    code, l2 = ben.json("POST", f"/api/accounts/{uid}/link", {"send": False})
    check(code == 200 and "/login/link?t=" in l2["link"] and len(mails) == n + 1, "Neuer Link ohne E-Mail")
    code, _ = ben.json("DELETE", f"/api/accounts/{uid}")
    code, acc = ben.json("GET", "/api/accounts")
    check(acc["users"] == [] and (data / "users" / uid / "dist" / "anna-kopf").is_dir(), "Konto gelöscht, Köpfe bleiben")

    # another web page may not write
    r = urllib.request.Request(base + "/api/accounts", data=b"{}", method="POST", headers={"Origin": "https://evil.example"})
    try:
        ben.op.open(r)
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check(code == 403, "Fremde Webseite darf nichts schreiben")
    srv.shutdown()
    print(f"\nAlle {ok_count} Prüfungen ok.")


if __name__ == "__main__":
    main()
