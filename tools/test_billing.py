#!/usr/bin/env python3
"""Test of self sign-up, the free trial and the payment (lookingportrait/billing.py + edit.py).
Runs the real edit.py handler on a temporary folder, with faked renders and a faked Payrexx. No models needed.

    python tools/test_billing.py
"""
import hashlib
import hmac
import json
import os
import re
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
import test_einfach as te  # noqa: E402  (sets SMTP_HOST=test, pops RUNPOD_API_KEY)
import edit  # noqa: E402
import driver7x7.editor_api as dapi  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from test_accounts import Client, check  # noqa: E402

# stands in for driver7x7/video_job.py: with --watermark it keeps a "clean" file, like the real job
FAKE_VIDEO = r'''
import json, sys
from pathlib import Path
a = sys.argv[1:]
g = lambda k: a[a.index(k) + 1]
d = Path(g("--series-dir")) / "video"; d.mkdir(parents=True, exist_ok=True)
s = {"mode": "video", "photo": Path(g("--photo")).stem, "video": Path(g("--video")).stem, "file": "portrait.mp4",
     "out_seconds": 5, "out_fps": 25}
if "--watermark" in a:
    keep = Path(g("--work")) / "video" / "clean"; keep.mkdir(parents=True, exist_ok=True)
    (keep / "portrait.mp4").write_bytes(b"CLEAN")
    (d / "portrait.mp4").write_bytes(b"MARKED " + g("--watermark").encode())
    s.update(clean=str(keep / "portrait.mp4"), watermark=True)
else:
    (d / "portrait.mp4").write_bytes(b"CLEAN")
(d / "poster.jpg").write_bytes(b"\xff\xd8\xff\xd9")
(d / "settings.json").write_text(json.dumps(s))
'''


class FakePayrexx:
    """Stands in for Billing.http: remembers the gateways, a test sets one to "confirmed"."""

    def __init__(self):
        self.gateways, self.calls = {}, []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        if method == "POST" and path == "Gateway/":
            gid = len(self.gateways) + 101
            self.gateways[gid] = {"id": gid, "status": "waiting", "amount": body["amount"], "currency": body["currency"], "referenceId": body["referenceId"],
                                  "link": f"https://test.payrexx.com/?payment={gid}", "body": body}
            return {"status": "success", "data": [self.gateways[gid]]}
        if m := re.match(r"^Gateway/(\d+)/$", path):
            return {"status": "success", "data": [self.gateways[int(m[1])]]}
        raise RuntimeError("unbekannt")

    def pay(self, oid):
        next(g for g in self.gateways.values() if g["referenceId"] == oid)["status"] = "confirmed"


def link_path(mail) -> str:
    u = urllib.parse.urlparse(re.search(r"https?://\S+/login/link\?t=\S+", mail.get_body(("plain",)).get_content())[0])
    return u.path + "?" + u.query


def login(base, mail) -> Client:
    c = Client(base)
    p = link_path(mail)
    code, page, _ = c.req("GET", p)
    check(code == 200 and "<button" in page, "Link aus der E-Mail: Seite mit Knopf")
    code, _, h = c.req("POST", "/login/link", form={"t": urllib.parse.parse_qs(p.split("?", 1)[1])["t"][0]})
    check(code == 303 and "lp_session=" in (h["Set-Cookie"] or ""), "Knopf: angemeldet")
    return c


def main():
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    data.mkdir()
    fake = tmp / "fake_render.py"
    fake.write_text(te.FAKE_RENDER.replace("time.sleep(0.5)", "time.sleep(0.05)"))
    fakev = tmp / "fake_video.py"
    fakev.write_text(FAKE_VIDEO)
    edit.SCRIPTS = {"cpu": str(fake), "gpu": str(fake)}
    dapi.VIDEO_SCRIPT = str(fakev)
    for k in ("PAYREXX_INSTANCE", "PAYREXX_API_KEY", "PAYREXX_WEBHOOK_KEY"):
        os.environ.pop(k, None)
    from lookingportrait.billing import Billing
    check(Billing(data, None, env={}).free_heads == 3, "Ohne Einstellung: 3 Gratis-Portraits gleichzeitig")
    os.environ["FREE_HEADS"] = "1"  # the checks below are written for 1 free head
    auth = edit.Auth(te.PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    mails = edit.ACCOUNTS.mail.sent
    edit.JOBS = Jobs(None, None, on_end=lambda t, s, u: edit.ACCOUNTS.record(t.owner, t.label, t.device, s, u))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    edit.PUBLIC_URL = base
    bill = edit.BILLING
    photo = te.jpeg(tmp / "Lea.jpg").read_bytes()
    new_head = lambda c, name: c.json("POST", f"/api/heads?name={name}&auto=1&full=0&device=auto", photo)

    # ---- sign up yourself
    anon = Client(base)
    code, page, _ = anon.req("GET", "/start")
    check(code == 200 and "Gratis testen" in page and 'name="email"' in page, "Seite /start: E-Mail-Feld und «Gratis testen»")
    check("Gratis testen" in anon.req("GET", "/login")[1], "Login-Seite zeigt den Weg zu /start")
    code, page, _ = anon.req("POST", "/login/email", form={"email": "bot@example.ch", "website": "http://spam"})
    check(code == 200 and not mails, "Roboter (verstecktes Feld gefüllt): keine E-Mail")
    code, page, _ = anon.req("POST", "/login/email", form={"email": "Lea@Example.ch", "from": "start"})
    check(code == 200 and "unterwegs" in page and len(mails) == 1 and mails[0]["To"] == "lea@example.ch", "Neue E-Mail: Link kommt per E-Mail")
    check(not edit.ACCOUNTS.by_email("lea@example.ch"), "Vor dem Klick gibt es noch kein Konto")
    h = mails[-1].get_body(("html",)).get_content()
    check("/login/link?t=" in h and "Jetzt starten" in h and "#ff4f2e" in h and mails[-1]["Message-ID"] and mails[-1]["Date"],
          "E-Mail: auch als HTML mit Knopf, mit Datum und Message-ID")
    lea = login(base, mails[-1])
    u = edit.ACCOUNTS.by_email("lea@example.ch")
    check(u and u["plan"] == "trial" and u["gpu_limit_usd"] == 1.0 and u["role"] == "user", "Klick macht ein Test-Konto (GPU-Grenze 1 USD)")
    check(lea.req("POST", "/login/link", form={"t": link_path(mails[-1]).split("t=")[1]})[0] == 410, "Link geht nur einmal")
    code, _, h = lea.req("GET", "/")
    check(code == 303 and h["Location"] == "/web/einfach.html", "Test-Konto landet im leichten Editor")
    me = lea.json("GET", "/api/me")[1]
    check(me["billing"]["trial"] and me["billing"]["price"] == "7" and me["billing"]["pay"] is False and not me["pro"],
          "/api/me: Test-Konto, Preis 7, Bezahlen noch nicht eingerichtet")
    anon.req("POST", "/login/email", form={"email": "lea@example.ch", "from": "start"})
    check(len(mails) == 2 and "Login" in mails[-1]["Subject"], "Bekannte E-Mail auf /start: normaler Login-Link")
    check(len(edit.ACCOUNTS.db["users"]) == 1, "Kein zweites Konto für die gleiche E-Mail")

    # ---- free trial: 1 head, link with watermark, no code, no ZIP
    code, r = new_head(lea, "lea")
    check(code == 200 and r["head"] == "lea", "Erstes Portrait startet")
    code, r = new_head(lea, "zwei")
    check(code == 402 and "Gratis ist 1 Portrait" in r, "Zweites Portrait während dem ersten: abgelehnt mit Erklärung")
    te.wait_jobs(lea)
    check(lea.json("GET", "/api/heads")[1] == ["lea"], "Portrait ist fertig")
    code, r = new_head(lea, "zwei")
    check(code == 402, "Zweites Gratis-Portrait: abgelehnt")
    code, sh = lea.json("POST", "/api/heads/lea/share")
    check(code == 200 and sh["url"] and sh["code"] is None and sh["paid"] is False, "Link geht, Code erst nach dem Freischalten")
    check(lea.req("GET", "/api/heads/lea/zip")[0] == 402, "ZIP im Editor: erst nach dem Freischalten")
    pub = urllib.parse.urlparse(sh["url"]).path
    code, page, h = anon.req("GET", pub)
    check(code == 200 and "Test-Fassung" in page and "Test · lookingportrait.com" in page and ".zip" not in page
          and "Kopieren</button>" not in page, "Demo-Seite: Schild «Test», kein Code, kein ZIP")
    check(h["X-Frame-Options"] == "SAMEORIGIN", "Demo-Seite lässt sich nicht in fremde Seiten einbetten")
    code, _, h = anon.req("GET", pub + "manifest.json")
    check(code == 200 and not h["Access-Control-Allow-Origin"], "Dateien: fremde Webseiten dürfen sie nicht laden")
    check(anon.req("GET", pub + "lea.zip")[0] == 402, "ZIP über den Link: erst nach dem Freischalten")
    code, r = lea.json("POST", "/api/heads/lea/variant", {"name": "lea-b"})
    check(code == 402, "Variante zählt als neues Portrait: abgelehnt")

    # ---- video in the trial: watermark, the clean file is kept
    run = {"mode": "video", "series": "lea-zwinkern", "photo": "lea", "video": "zwinkern", "sample": True, "seconds": 5, "device": "auto"}
    check(lea.json("POST", "/api/driver/run", run)[0] == 200, "Video startet")
    check(lea.json("POST", "/api/driver/run", {**run, "mode": "grid", "series": "x"})[0] == 403, "7×7 gehört nicht zum Test")
    te.wait_jobs(lea)
    v = next(s for s in lea.json("GET", "/api/driver")[1]["series"] if s["name"] == "lea-zwinkern")["video"]
    check(v["settings"]["watermark"] is True and "clean" not in v["settings"], "Video hat ein Wasserzeichen (kein Server-Pfad in der Antwort)")
    vpath = v["url"].split("?")[0]
    check(lea.req("GET", vpath)[1].startswith("MARKED lookingportrait.com"), "Das Video zum Laden ist das mit Wasserzeichen")

    # ---- pay
    code, r = lea.json("POST", "/api/heads/lea/buy")
    check(code == 402 and "noch nicht eingerichtet" in r, "Ohne Payrexx-Schlüssel: klare Meldung")
    pay = FakePayrexx()
    bill.instance, bill.key, bill.http = "test", "secret", pay
    check(lea.json("GET", "/api/me")[1]["billing"]["pay"] is True, "Mit Schlüsseln: Bezahlen ist an")
    code, r = lea.json("POST", "/api/heads/lea/buy")
    g = pay.gateways[101]
    check(code == 200 and r["link"] == g["link"] and g["amount"] == 700 and g["body"]["currency"] == "CHF"
          and g["body"]["fields"]["email"]["value"] == "lea@example.ch", "Kaufen: Bezahl-Seite für CHF 7.00 mit der E-Mail")
    b = lea.json("GET", "/api/me")[1]["billing"]
    check(b["currencies"] == ["CHF", "EUR", "USD"] and b["currency"] == "CHF", "/api/me nennt die Währungen; das Konto merkt sich CHF")
    oid = g["referenceId"]
    back = urllib.parse.urlparse(g["body"]["successRedirectUrl"])
    check(back.path == "/pay/back" and f"o={oid}" in back.query, "Rückweg führt zu /pay/back")
    code, _, h = lea.req("GET", f"/pay/back?o={oid}&r=cancel")
    check(code == 303 and "pay=cancel" in h["Location"] and h["Location"].endswith("#fertig=lea"), "Abbrechen: zurück zum Portrait")
    code, _, h = lea.req("GET", f"/pay/back?o={oid}")
    check("pay=wait" in h["Location"] and lea.json("GET", "/api/heads/lea/share")[1]["paid"] is False,
          "Rückweg ohne Zahlung schaltet nichts frei")
    check(anon.req("POST", "/pay/hook", body={"transaction": {"status": "confirmed", "referenceId": oid, "amount": 700}}, origin=False)[0] == 200
          and lea.json("GET", "/api/heads/lea/share")[1]["paid"] is False, "Gefälschter Webhook schaltet nichts frei")
    check(anon.req("GET", "/pay/back?o=lp-0000000000000000")[0] == 404, "Unbekannte Bestellung: 404")
    pay.pay(oid)
    code, _, h = lea.req("GET", f"/pay/back?o={oid}")
    check(code == 303 and "pay=ok" in h["Location"], "Nach der Zahlung: Rückweg sagt ok")
    sh = lea.json("GET", "/api/heads/lea/share")[1]
    check(sh["paid"] is True and "<looking-portrait" in sh["code"], "Portrait ist freigeschaltet: Code ist da")
    check(lea.req("GET", "/api/heads/lea/zip")[0] == 200, "ZIP im Editor geht")
    code, page, h = anon.req("GET", pub)
    check("Test-Fassung" not in page and "Kopieren</button>" in page and not h["X-Frame-Options"], "Demo-Seite: ohne Schild, mit Code")
    check(anon.req("GET", pub + "manifest.json")[2]["Access-Control-Allow-Origin"] == "*", "Dateien: fremde Webseiten dürfen sie laden")
    check(anon.req("GET", pub + "lea.zip")[0] == 200, "ZIP über den Link geht")
    check(lea.req("GET", vpath)[1] == "CLEAN", "Video: jetzt ohne Wasserzeichen, ohne neu zu rechnen")
    u = edit.ACCOUNTS.by_email("lea@example.ch")
    check(u["paid"] == ["lea"] and u["gpu_limit_usd"] == 2.0, "Konto: Kopf bezahlt, GPU-Grenze +1 USD")
    n = len(pay.calls)
    lea.req("GET", f"/pay/back?o={oid}")
    check(len(pay.calls) == n and edit.ACCOUNTS.by_email("lea@example.ch")["gpu_limit_usd"] == 2.0, "Zweimal bestätigen: nur einmal freigeschaltet")
    check(lea.json("POST", "/api/heads/lea/buy")[1] == {"paid": True}, "Schon bezahlt: keine zweite Bezahl-Seite")
    check(lea.json("POST", "/api/heads/lea/variant", {"name": "lea-b"})[0] == 200, "Variante vom bezahlten Portrait geht")
    te.wait_jobs(lea)
    check(lea.json("GET", "/api/heads/lea-b/share")[1]["paid"] is True, "Die Variante ist auch freigeschaltet")
    check(lea.json("POST", "/api/heads/lea/rename", {"to": "lea-neu"})[0] == 200
          and lea.json("GET", "/api/heads/lea-neu/share")[1]["paid"] is True, "Umbenennen: bleibt freigeschaltet")

    # ---- the next free head, and the webhook
    code, r = new_head(lea, "zwei")
    check(code == 200 and r["head"] == "zwei", "Nach dem Freischalten: Platz für ein neues Gratis-Portrait")
    te.wait_jobs(lea)
    check(lea.json("GET", "/api/me")[1]["billing"]["unpaid"] == ["zwei"], "/api/me nennt das Portrait, das noch nicht bezahlt ist")
    b = lea.json("GET", "/api/me")[1]["billing"]
    check(b["jobs_limit"] == 6 + 10 * len(b["paid"]) and isinstance(b["jobs_used"], int), "/api/me nennt, wie oft diesen Monat erstellt wurde und wie oft es geht")
    lea.json("POST", "/api/heads/zwei/buy")
    oid2 = pay.gateways[102]["referenceId"]
    pay.pay(oid2)
    code = anon.req("POST", "/pay/hook", body={"transaction": {"id": 1, "status": "confirmed", "invoice": {"referenceId": oid2}}}, origin=False)[0]
    check(code == 200 and lea.json("GET", "/api/heads/zwei/share")[1]["paid"] is True, "Webhook von Payrexx schaltet frei (nach Rückfrage bei Payrexx)")
    new_head(lea, "drei")
    te.wait_jobs(lea)
    lea.json("POST", "/api/heads/drei/buy")
    oid3 = pay.gateways[103]["referenceId"]
    bill.hook_key = "hook-key"
    raw = json.dumps({"transaction": {"status": "confirmed", "referenceId": oid3, "amount": 700}}).encode()
    check(anon.req("POST", "/pay/hook", body=raw, origin=False)[0] == 403, "Webhook mit Schlüssel: ohne Signatur abgelehnt")
    n = len(pay.calls)
    r = urllib.request.Request(base + "/pay/hook", data=raw, method="POST", headers={
        "X-Webhook-Signature": hmac.new(b"hook-key", raw, hashlib.sha256).hexdigest(), "Content-Type": "application/json"})
    with urllib.request.urlopen(r) as res:
        check(res.status == 200 and lea.json("GET", "/api/heads/drei/share")[1]["paid"] is True and len(pay.calls) == n,
              "Webhook mit richtiger Signatur schaltet frei")
    bill.hook_key = ""

    # ---- team pack: 10 portraits for CHF 50 in one payment
    b = lea.json("GET", "/api/me")[1]["billing"]
    check(b["pack"] == {"heads": 10, "price": "50", "each": "5"} and b["credits"] == 0, "/api/me nennt das Team-Paket: 10 für CHF 50")
    check(Billing(data, None, env={"PACK_HEADS": "0"}).pack_heads == 0, "PACK_HEADS=0: kein Team-Paket")
    new_head(lea, "vier")
    te.wait_jobs(lea)
    code, r = lea.json("POST", "/api/heads/vier/buy", {"pack": True})
    g = pay.gateways[104]
    check(code == 200 and r["link"] == g["link"] and g["amount"] == 5000 and g["body"]["sku"] == "pack"
          and "Team-Paket, 10 Portraits" in g["body"]["purpose"], "Team-Paket kaufen: Bezahl-Seite für CHF 50.00")
    check(lea.json("GET", "/api/me")[1]["billing"]["credits"] == 0, "Vor der Zahlung: noch nichts im Paket")
    pay.pay(g["referenceId"])
    lea.req("GET", f"/pay/back?o={g['referenceId']}")
    lea.req("GET", f"/pay/back?o={g['referenceId']}")
    b = lea.json("GET", "/api/me")[1]["billing"]
    check(lea.json("GET", "/api/heads/vier/share")[1]["paid"] is True and b["credits"] == 9,
          "Nach der Zahlung: dieses Portrait ist frei, 9 bleiben im Paket (auch bei zweimal bestätigen)")
    new_head(lea, "fuenf")
    te.wait_jobs(lea)
    n = len(pay.gateways)
    code, r = lea.json("POST", "/api/heads/fuenf/buy")
    check(code == 200 and r == {"paid": True, "credits": 8} and len(pay.gateways) == n
          and lea.json("GET", "/api/heads/fuenf/share")[1]["paid"] is True, "Nächstes Portrait: frei mit dem Paket, ohne Bezahl-Seite")
    check(lea.json("POST", "/api/heads/fuenf/buy")[1] == {"paid": True}
          and lea.json("GET", "/api/me")[1]["billing"]["credits"] == 8, "Schon frei: braucht kein zweites aus dem Paket")
    orders = json.loads((data / ".orders.json").read_text()).values()
    check(sum(o["chf"] for o in orders if o["state"] == "paid") == 7 * 3 + 50
          and [o["head"] for o in orders if o.get("credit")] == ["fuenf"], "Bestellungen: CHF 50 einmal, das Paket-Portrait mit CHF 0")
    edit.ACCOUNTS.add_credits(edit.ACCOUNTS.by_email("lea@example.ch")["id"], -8)
    new_head(lea, "sechs")
    te.wait_jobs(lea)
    code, r = lea.json("POST", "/api/heads/sechs/buy")
    check(code == 200 and r.get("link") and pay.gateways[105]["amount"] == 700, "Paket leer: wieder die Bezahl-Seite für CHF 7")

    # ---- currency: the person chooses CHF, EUR or USD, the number is the same
    code, r = lea.json("POST", "/api/heads/sechs/buy", {"currency": "EUR"})
    g = pay.gateways[106]
    check(code == 200 and g["amount"] == 700 and g["body"]["currency"] == "EUR", "Kaufen in EUR: Bezahl-Seite für EUR 7.00")
    o = json.loads((data / ".orders.json").read_text())[g["referenceId"]]
    check(o["currency"] == "EUR" and o["chf"] == 7, "Bestellung merkt sich die Währung")
    check(lea.json("GET", "/api/me")[1]["billing"]["currency"] == "EUR", "Das Konto merkt sich die Währung")
    code, r = lea.json("POST", "/api/heads/sechs/buy")
    check(pay.gateways[107]["body"]["currency"] == "EUR", "Ohne Angabe: die Währung des Kontos")
    code, r = lea.json("POST", "/api/heads/sechs/buy", {"currency": "GBP"})
    check(code == 200 and pay.gateways[108]["body"]["currency"] == "EUR", "Unbekannte Währung: die des Kontos, nie etwas anderes")
    code, r = lea.json("POST", "/api/heads/sechs/buy", {"currency": "usd", "pack": True})
    g = pay.gateways[109]
    check(g["amount"] == 5000 and g["body"]["currency"] == "USD", "Team-Paket in USD: 50.00")
    g["status"], g["currency"] = "confirmed", "CHF"   # 50 of another currency must not unlock an order in USD
    lea.req("GET", f"/pay/back?o={g['referenceId']}")
    check(lea.json("GET", "/api/heads/sechs/share")[1]["paid"] is False, "Bezahlt in falscher Währung schaltet nichts frei")
    g["currency"] = "USD"
    code, _, h = lea.req("GET", f"/pay/back?o={g['referenceId']}")
    check("pay=ok" in h["Location"] and lea.json("GET", "/api/heads/sechs/share")[1]["paid"] is True, "Bezahlt in USD: freigeschaltet")
    only = edit.Billing(data, edit.ACCOUNTS, {"CURRENCIES": "eur, xyz"})
    check(only.currencies == ["EUR"] and only.currency(None, "USD") == "EUR", "CURRENCIES schränkt die Währungen ein")
    edit.ACCOUNTS.add_credits(edit.ACCOUNTS.by_email("lea@example.ch")["id"], -9)

    # ---- jobs per month
    bill.trial_renders = -20  # lea has 5 paid heads: 50 jobs per month, minus 20 = 30
    check(bill.job_refused(edit.ACCOUNTS.by_email("lea@example.ch")) is None, "Bezahlte Köpfe geben mehr Rechnungen pro Monat")
    anon.req("POST", "/login/email", form={"email": "tim@example.ch"})
    tim = login(base, mails[-1])
    code, r = new_head(tim, "tim")
    check(code == 402 and "diesen Monat" in r, "Grenze für Rechnungen pro Monat im Test")
    bill.trial_renders = 6

    # ---- invited friends and the admin: nothing changes
    ben = Client(base)
    ben.req("POST", "/login", form={"password": te.PW})
    inv = ben.json("POST", "/api/accounts", {"email": "anna@example.ch", "name": "Anna"})[1]
    anna = Client(base)
    anna.req("POST", "/login/link", form={"t": inv["link"].split("t=")[1]})
    check(anna.json("GET", "/api/me")[1]["billing"]["trial"] is False, "Eingeladenes Konto ist kein Test-Konto")
    check(new_head(anna, "a1")[0] == 200, "Eingeladen: erstes Portrait")
    te.wait_jobs(anna)
    check(new_head(anna, "a2")[0] == 200, "Eingeladen: zweites Portrait geht auch")
    te.wait_jobs(anna)
    sh = anna.json("POST", "/api/heads/a1/share")[1]
    check(sh["paid"] is True and sh["code"] and anna.req("GET", "/api/heads/a1/zip")[0] == 200, "Eingeladen: Code und ZIP wie bisher")
    check("Test-Fassung" not in anon.req("GET", urllib.parse.urlparse(sh["url"]).path)[1], "Eingeladen: Demo-Seite ohne Schild")
    check(new_head(ben, "b1")[0] == 200, "Admin: wie bisher")
    te.wait_jobs(ben)
    sh = ben.json("POST", "/api/heads/b1/share")[1]
    check(sh["paid"] is True and anon.req("GET", urllib.parse.urlparse(sh["url"]).path + "manifest.json")[2]["Access-Control-Allow-Origin"] == "*",
          "Admin: Demo-Link wie bisher")
    users = ben.json("GET", "/api/accounts")[1]["users"]
    lu = next(x for x in users if x["email"] == "lea@example.ch")
    check(lu["plan"] == "trial" and sorted(lu["paid"]) == ["drei", "fuenf", "lea-neu", "sechs", "vier", "zwei"] and lu["credits"] == 0, "Konten-Seite bekommt Abo und bezahlte Köpfe")
    tu = next(x for x in users if x["email"] == "tim@example.ch")
    ben.json("POST", f"/api/accounts/{tu['id']}", {"plan": "friend"})
    check(new_head(tim, "tim")[0] == 200, "Admin stellt ein Konto auf «friend»: keine Test-Grenzen mehr")
    te.wait_jobs(tim)

    # ---- sign-up off
    edit.SIGNUP = False
    code, _, h = anon.req("GET", "/start")
    check(code == 303 and h["Location"] == "/login", "SIGNUP=0: /start führt zum Login")
    n = len(mails)
    anon.req("POST", "/login/email", form={"email": "neu@example.ch"})
    check(len(mails) == n, "SIGNUP=0: unbekannte E-Mail bekommt nichts")
    edit.SIGNUP = True

    # ---- deleted heads leave the trash after 30 days (the privacy page says so)
    check(tim.req("DELETE", "/api/heads/tim")[0] == 200, "Portrait löschen")
    trash = edit.ACCOUNTS.space(tu["id"]) / "dist" / ".papierkorb"
    check(len(list(trash.iterdir())) == 1 and edit.empty_trash_once(data) == 0, "Gelöschtes Portrait liegt im Papierkorb")
    check(edit.empty_trash_once(data, time.time() + 31 * 86400) == 1 and not list(trash.iterdir()), "Nach 30 Tagen ist es endgültig weg")
    check((data / "users" / tu["id"] / "dist").is_dir() and lea.json("GET", "/api/heads")[1], "Andere Portraits bleiben")

    # ---- the watermark of the real video job
    import cv2
    import numpy as np
    sys.path.insert(0, str(ROOT / "driver7x7"))
    import video_job
    fr = tmp / "frames"
    fr.mkdir()
    img = np.full((512, 512, 3), 120, np.uint8)
    cv2.imwrite(str(fr / "f_00001.jpg"), img)
    out = cv2.imread(str(video_job.stamp(fr, tmp / "wm", "lookingportrait.com") / "f_00001.jpg"))
    diff = np.abs(out.astype(int) - 120).max(axis=2) > 40
    ys, xs = np.nonzero(diff)
    check(diff.sum() > 300 and ys.min() > 512 * 0.85 and xs.min() > 512 * 0.4 and not diff[:400].any(),
          "Video-Wasserzeichen: kleiner Text unten rechts, der Rest bleibt gleich")

    srv.shutdown()
    import test_accounts
    print(f"\nAlles gut: {test_accounts.ok_count} Prüfungen.")


if __name__ == "__main__":
    main()
