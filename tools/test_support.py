#!/usr/bin/env python3
"""Test of the support chat (lookingportrait/support.py + edit.py + web/hilfe.js + web/support.html).
Runs the real edit.py handler on a temporary folder, with the web site's demo head as the customer's portrait.
No models, no GPU. Emails stay in a list.

    python tools/test_support.py [--no-browser] [--shots=folder]      (needs pillow; node + playwright for the browser part)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ["SMTP_HOST"] = "test"  # Mail keeps the messages in a list
os.environ["SMTP_USER"] = "hello@lookingportrait.com"
os.environ.pop("RUNPOD_API_KEY", None)
os.environ.pop("SUPPORT_MAIL", None)
import edit  # noqa: E402
from lookingportrait import support as support_mod  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from test_accounts import PW, Client, check  # noqa: E402


def demo_head(dist: Path, name: str):
    """The demo head of the web site as a portrait of an account."""
    d = dist / name
    shutil.copytree(ROOT / "site" / "demo" / "v3", d)
    man = json.loads((d / "manifest.json").read_text())
    man["name"] = name
    (d / "manifest.json").write_text(json.dumps(man))


def login(ben: Client, base: str, email: str, name: str) -> tuple[Client, str]:
    code, inv = ben.json("POST", "/api/accounts", {"email": email, "name": name, "send": False})
    assert code == 200, inv
    c = Client(base)
    tok = urllib.parse.parse_qs(urllib.parse.urlparse(inv["link"]).query)["t"][0]
    assert c.req("POST", "/login/link", form={"t": tok}, origin=False)[0] == 303
    return c, inv["id"]


def body(mail) -> str:
    return mail.get_body(("plain",)).get_content()


def main():
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    (data / "dist").mkdir(parents=True)
    auth = edit.Auth(PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    edit.PUBLIC_URL = ""
    edit.SIGNUP = False
    edit.JOBS = Jobs(None, None, on_end=lambda *a: None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    mails = edit.ACCOUNTS.mail.sent

    ben = Client(base)
    assert ben.req("POST", "/login", form={"password": PW})[0] == 303
    anna, uid = login(ben, base, "anna@example.ch", "Anna")
    marc, uid2 = login(ben, base, "marc@example.ch", "")
    demo_head(data / "users" / uid / "dist", "anna-kopf")
    demo_head(data / "users" / uid2 / "dist", "marc-kopf")

    # ---- empty
    check(Client(base).req("GET", "/api/support")[0] == 401, "ohne Login: 401")
    code, s = anna.json("GET", "/api/support")
    check(code == 200 and s == {"admin": False, "messages": [], "unread": 0, "mail": True}, "Kundin: leeres Gespräch")
    code, s = ben.json("GET", "/api/support")
    check(code == 200 and s["admin"] and s["threads"] == [] and s["unread"] == 0, "Admin: noch kein Gespräch")

    # ---- the customer writes
    code, s = anna.json("POST", "/api/support", {"text": "  Hallo, der Hintergrund wackelt.\r\n\r\n\r\n\r\nWas tun?  ", "head": "anna-kopf"})
    check(code == 200 and len(s["messages"]) == 1 and s["messages"][0]["head"] == "anna-kopf" and s["messages"][0]["by"] == "user",
          "Kundin schreibt: Nachricht mit ihrem Portrait")
    check(s["messages"][0]["text"] == "Hallo, der Hintergrund wackelt.\n\nWas tun?", "Text wird aufgeräumt")
    check(len(mails) == 1 and mails[0]["To"] == "hello@lookingportrait.com" and "Anna" in mails[0]["Subject"]
          and "Hintergrund wackelt" in body(mails[0]) and f"/web/support.html?u={uid}" in body(mails[0]) and "anna-kopf" in body(mails[0]),
          "Admin bekommt eine E-Mail mit Text, Portrait und Link")
    check(mails[0]["Reply-To"] == "anna@example.ch", "Antwort auf die E-Mail geht an die Kundin")
    code, s = anna.json("POST", "/api/support", {"text": "Noch etwas", "head": "ben-kopf"})
    check(code == 200 and "head" not in s["messages"][1], "Fremdes oder falsches Portrait wird nicht angehängt")
    check(len(mails) == 1, "Zweite Nachricht kurz danach: keine zweite E-Mail")
    check(anna.json("POST", "/api/support", {"text": "   "})[0] == 400, "Leere Nachricht: abgelehnt")
    code, s = anna.json("POST", "/api/support", {"text": "x" * 9000})
    check(code == 200 and len(s["messages"][-1]["text"]) == support_mod.MAX_TEXT, "Sehr lange Nachricht wird gekürzt")

    # ---- only the admin sees other conversations
    check(anna.req("GET", f"/api/support/{uid}")[0] == 403 and marc.req("GET", f"/api/support/{uid}")[0] == 403, "Kunden sehen fremde Gespräche nicht")
    check(marc.json("POST", f"/api/support/{uid}", {"text": "hi"})[0] in (403, 404), "Kunden können nicht als Support schreiben")
    code, s = marc.json("GET", "/api/support")
    check(s["messages"] == [], "Anderer Kunde: eigenes, leeres Gespräch")
    check(anna.req("GET", f"/api/support/{uid}/pic/anna-kopf")[0] == 403, "Kunden-Bilder über die Support-Adresse: nur Admin")
    code, _, h = anna.req("GET", "/web/support.html")
    check(code == 303 and h["Location"] == "/web/einfach.html", "Seite «Support» ist nur für den Admin")

    # ---- the admin reads and answers
    code, s = ben.json("GET", "/api/support")
    check(len(s["threads"]) == 1 and s["threads"][0]["id"] == uid and s["threads"][0]["unread"] == 3 and s["unread"] == 3
          and s["threads"][0]["name"] == "Anna", "Admin: 1 Gespräch, 3 neue Nachrichten")
    code, t = ben.json("GET", f"/api/support/{uid}")
    check(code == 200 and t["user"]["email"] == "anna@example.ch" and [h["name"] for h in t["heads"]] == ["anna-kopf"]
          and len(t["messages"]) == 3, "Admin: Gespräch mit Konto und Portraits")
    code, pic, h = ben.req("GET", f"/api/support/{uid}/pic/anna-kopf")
    check(code == 200 and h["Content-Type"] == "image/jpeg", "Admin: Bild vom Portrait der Kundin")
    check(ben.req("GET", f"/api/support/{uid}/pic/gibtsnicht")[0] == 404 and ben.req("GET", "/api/support/000000000000")[0] == 404,
          "Unbekanntes Portrait / Konto: 404")
    ben.json("POST", f"/api/support/{uid}/seen", {})
    check(ben.json("GET", "/api/support")[1]["unread"] == 0, "Gelesen: nichts mehr neu")
    code, t = ben.json("POST", f"/api/support/{uid}", {"text": "Hoi Anna. Ich habe den Bereich für dich angepasst."})
    check(code == 200 and t["messages"][-1]["by"] == "admin", "Admin antwortet")
    check(len(mails) == 2 and mails[1]["To"] == "anna@example.ch" and "Bereich für dich angepasst" in body(mails[1])
          and "/web/einfach.html?hilfe=1" in body(mails[1]), "Kundin bekommt eine E-Mail mit der Antwort und Link")
    code, s = anna.json("GET", "/api/support")
    check(s["unread"] == 1 and s["messages"][-1]["by"] == "admin", "Kundin: 1 neue Antwort")
    anna.json("POST", "/api/support/seen", {})
    check(anna.json("GET", "/api/support")[1]["unread"] == 0, "Kundin hat gelesen")

    # ---- emails: one per burst, again when the other side has read
    code, s = anna.json("POST", "/api/support", {"text": "Danke!"})
    check(len(mails) == 3, "Admin hat gelesen, neue Nachricht: wieder eine E-Mail")
    ben.json("POST", f"/api/support/{uid}", {"text": "Gern."})
    check(len(mails) == 4, "Kundin hat gelesen, neue Antwort: wieder eine E-Mail")
    ben.json("POST", f"/api/support/{uid}", {"text": "Schönen Tag."})
    check(len(mails) == 4, "Gleich noch eine Antwort: keine zweite E-Mail")

    # ---- the admin writes first; «view as» stays the admin
    code, t = ben.json("POST", f"/api/support/{uid2}", {"text": "Hallo Marc, brauchst du Hilfe?"})
    check(code == 200 and marc.json("GET", "/api/support")[1]["unread"] == 1, "Admin schreibt einem Kunden zuerst")
    ben.json("POST", "/api/view", {"id": uid})
    code, s = ben.json("GET", "/api/support")
    check(s["admin"] and len(s["threads"]) == 2, "«Ansehen als»: der Admin bleibt im Support der Admin")
    check(ben.json("GET", "/api/heads")[1] == ["anna-kopf"], "«Ansehen als»: Admin sieht das Portrait der Kundin")
    ben.json("POST", "/api/view", {"id": None})

    # ---- too many, kept on disk, account deleted
    for i in range(30):
        code, _ = marc.json("POST", "/api/support", {"text": f"spam {i}"})
        if code == 429:
            break
    check(code == 429 and i == 20, "Zu viele Nachrichten in kurzer Zeit: Pause")
    again = support_mod.Support(data, edit.ACCOUNTS)
    check(len(again.messages(uid)) == 7 and again.unread(uid, "user") == 2, "Gespräche bleiben nach einem Neustart")
    q = urllib.request.Request(base + "/api/support", data=b'{"text":"x"}', method="POST", headers={"Origin": "https://evil.example"})
    try:
        anna.op.open(q)
        code = 200
    except Exception as e:  # noqa: BLE001
        code = getattr(e, "code", 0)
    check(code == 403, "Fremde Webseite darf nichts schreiben")

    # ---- the answer mail comes in the language of the account
    edit.ACCOUNTS.update(uid2, {"lang": "en"})
    n = len(mails)
    ben.json("POST", f"/api/support/{uid2}", {"text": "Please slow down."})
    check(len(mails) == n + 1 and mails[-1]["Subject"] == "Answer from Looking Portrait support" and "We answered you" in body(mails[-1])
          and "Please slow down." in body(mails[-1]), "Englisches Konto: Antwort-Mail auf Englisch")

    print(f"\n{check.__globals__['ok_count']} Server-Prüfungen ok")

    if "--no-browser" not in sys.argv:
        cookie = next(c.value for c in anna.jar if c.name == "lp_session")
        admin = next(c.value for c in ben.jar if c.name == "lp_session")
        r = subprocess.run(["node", str(ROOT / "tools" / "test_support.js"), base, cookie, admin, uid,
                            *[a.split("=", 1)[1] for a in sys.argv if a.startswith("--shots=")]])
        if r.returncode:
            raise SystemExit("FEHLER im Browser-Test")

    code, _ = ben.json("DELETE", f"/api/accounts/{uid2}")
    check(code == 200 and all(t["id"] != uid2 for t in ben.json("GET", "/api/support")[1]["threads"])
          and uid2 not in json.loads((data / ".support.json").read_text()), "Konto gelöscht: sein Gespräch ist weg")
    srv.shutdown()
    print("\nAlles ok.")


if __name__ == "__main__":
    main()
