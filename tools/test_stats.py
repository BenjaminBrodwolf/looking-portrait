#!/usr/bin/env python3
"""Test of the admin's numbers (lookingportrait/stats.py + edit.py + web/stats.html).
Runs the real edit.py handler on a temporary folder. No models, no GPU. Emails stay in a list.

    python tools/test_stats.py [--no-browser] [--shots=folder]      (node + playwright for the browser part)
"""
import array
import gzip
import json
import os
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
for k in ("RUNPOD_API_KEY", "PAYREXX_INSTANCE", "PAYREXX_API_KEY", "STATS_TZ"):
    os.environ.pop(k, None)
import edit  # noqa: E402
from lookingportrait import stats as stats_mod  # noqa: E402
from lookingportrait import visits as visits_mod  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from test_accounts import PW, Client, check, make_head  # noqa: E402

DAY = 86400


def body(mail) -> str:
    return mail.get_body(("plain",)).get_content()


def main():
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    (data / "dist").mkdir(parents=True)
    now = time.time()
    auth = edit.Auth(PW, data / ".editor-secret")
    acc = edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    # an account from before the counting began: its sign-up day and last login come from .accounts.json
    old = acc.create("alt@example.ch", "Alt", by="signup", plan="trial")
    acc.db["users"][old["id"]].update(created=now - 10 * DAY, last_login=now - 9 * DAY)
    acc._save()
    edit.PUBLIC_URL = ""
    edit.SIGNUP = True
    edit.BILLING = None
    edit.JOBS = Jobs(None, None, on_end=lambda *a: None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    mails = acc.mail.sent

    # ---- only the admin
    check(Client(base).req("GET", "/api/stats")[0] == 401, "ohne Login: 401")
    ben = Client(base)
    assert ben.req("POST", "/login", form={"password": PW})[0] == 303
    code, s = ben.json("GET", "/api/stats?days=30")
    check(code == 200 and len(s["days"]) == 30 and s["days"][-1] == stats_mod.day_of(now), "Admin: 30 Tage, der letzte ist heute")
    check(s["now"]["accounts"] == 1 and s["now"]["trial"] == 1 and s["period"]["signups"] == 1 and s["series"]["signups_self"][-11] == 1,
          "Altes Konto: Registrierung am richtigen Tag (aus den Konten)")
    check(s["period"]["logins"] == 1 and s["series"]["logins"][-10] == 1, "Altes Konto: letzte Anmeldung zählt als 1 Anmeldung")
    check(s["series"]["logins"][-1] == 0 and s["series"]["active"][-1] == 0, "Der Admin selbst zählt nicht mit")
    check(abs(s["start"] - now) < 60, "Start der Zählung ist notiert")

    # ---- sign up, invite, log in
    def signup(email):
        c = Client(base)
        c.req("POST", "/login/email", form={"email": email, "from": "start"})
        tok = body(mails[-1]).split("t=")[1].split()[0]
        assert c.req("POST", "/login/link", form={"t": tok}, origin=False)[0] == 303
        return c, acc.by_email(email)["id"]

    anna, a_id = signup("anna@example.ch")
    marc, m_id = signup("marc@example.ch")
    code, inv = ben.json("POST", "/api/accounts", {"email": "freund@example.ch", "name": "Freund", "send": False})
    f_id = inv["id"]
    fr = Client(base)
    tok = urllib.parse.parse_qs(urllib.parse.urlparse(inv["link"]).query)["t"][0]
    assert fr.req("POST", "/login/link", form={"t": tok}, origin=False)[0] == 303
    anna.req("POST", "/login/email", form={"email": "anna@example.ch"})  # a second login of Anna
    tok = body(mails[-1]).split("t=")[1].split()[0]
    assert anna.req("POST", "/login/link", form={"t": tok}, origin=False)[0] == 303
    anna.json("GET", "/api/me")
    anna.json("GET", "/api/me")
    check(anna.req("GET", "/api/stats")[0] == 403, "Kundin: keine Zahlen (403)")
    code, _, h = anna.req("GET", "/web/stats.html")
    check(code == 303 and h["Location"] == "/web/einfach.html", "Seite «Statistik» ist nur für den Admin")
    check(ben.req("GET", "/web/stats.html")[0] == 200, "Admin bekommt die Seite")

    code, s = ben.json("GET", "/api/stats?days=7")
    se = s["series"]
    check(len(s["days"]) == 7 and se["signups_self"][-1] == 2 and se["signups_invite"][-1] == 1, "Heute: 2 selbst registriert, 1 eingeladen")
    check(se["logins"][-1] == 4, f"Heute: 4 Anmeldungen (Anna 2, Marc 1, Freund 1): {se['logins'][-1]}")
    check(se["active"][-1] == 3 and s["now"]["active_today"] == 3 and s["now"]["active_7"] == 3, "Heute: 3 aktive Konten (jedes einmal)")
    check(s["now"]["active_30"] == 4, "In 30 Tagen aktiv: auch das alte Konto")
    seen = [json.loads(ln) for ln in (data / ".events.jsonl").read_text().splitlines()]
    check(sum(1 for e in seen if e["ev"] == "seen" and e["uid"] == a_id) == 1, "«Aktiv» steht einmal pro Konto und Tag in der Datei")
    check(any(e["ev"] == "login" and e.get("adm") for e in seen), "Anmeldung vom Admin ist als Admin markiert")

    # ---- portraits, jobs, payments
    for uid, names in ((a_id, ["anna-1", "anna-2", "anna-3", "anna-2-preview"]), (m_id, ["marc-1"]), (f_id, ["freund-1"])):
        for n in names:
            make_head(data / "users" / uid / "dist", n)
    man = data / "users" / a_id / "dist" / "anna-3" / "manifest.json"
    man.write_text(json.dumps({**json.loads(man.read_text()), "variant_of": "anna-1"}))
    make_head(data / "dist", "ben-kopf")
    use = [
        (2, a_id, "anna-1: neues Portrait", "cpu", 200, 0, {"page": "editor", "head": "anna-1", "state": "done"}),
        (2, a_id, "anna-2: neues Portrait (schnelle Probe)", "cpu", 30, 0, {}),  # an old line: no page, no state
        (1, a_id, "anna-2: neu erstellen", "gpu", 60, 0.04, {"page": "editor", "head": "anna-2", "state": "done"}),
        (1, a_id, "anna-1: Video 10 s", "gpu", 120, 0.11, {"page": "driver", "state": "done"}),
        (1, a_id, "anna-1: alle 49", "gpu", 100, 0.09, {"page": "driver", "state": "error"}),
        (0, m_id, "marc-1: neues Portrait", "gpu", 20, 0, {"page": "editor", "head": "marc-1", "state": "error", "retry": True}),  # GPU failed …
        (0, m_id, "marc-1: neues Portrait", "cpu", 180, 0, {"page": "editor", "head": "marc-1", "state": "done"}),  # … the server made it
        (0, f_id, "freund-1: neues Portrait", "gpu", 50, 0.03, {"page": "editor", "head": "freund-1", "state": "done"}),
        (0, "admin", "ben-kopf: neues Portrait", "gpu", 50, 0.5, {"page": "editor", "head": "ben-kopf", "state": "done"}),
        (40, a_id, "uralt: neues Portrait", "gpu", 50, 0.2, {}),  # before the 7 days; the portrait is deleted since
    ]
    with open(data / ".usage.jsonl", "a") as f:
        for ago, uid, label, dev, secs, usd, more in use:
            f.write(json.dumps({"t": round(now - ago * DAY), "uid": uid, "label": label, "device": dev, "seconds": secs, "usd": usd, **more}) + "\n")
    (data / ".orders.json").write_text(json.dumps({
        "lp-0000000000000001": {"uid": a_id, "head": "anna-1", "chf": 7, "cents": 700, "gateway": 1, "state": "paid",
                                "created": round(now - DAY), "paid_at": round(now - DAY)},
        "lp-0000000000000002": {"uid": m_id, "head": "marc-1", "chf": 7, "cents": 700, "gateway": 2, "state": "open", "created": round(now)},
        "lp-0000000000000003": {"uid": a_id, "head": "weg", "chf": 9, "cents": 900, "currency": "EUR", "gateway": 3, "state": "paid",
                                "created": round(now - 50 * DAY), "paid_at": round(now - 50 * DAY)}}))
    acc.update(a_id, {"paid": ["anna-1"]})
    acc.update(old["id"], {"paid": ["geschenk"]})
    make_head(data / "users" / old["id"] / "dist", "geschenk")
    marc.json("POST", "/api/support", {"text": "Hallo"})

    code, s = ben.json("GET", "/api/stats?days=7")
    se, n = s["series"], s["now"]
    check(se["portraits"][-3:] == [2, 0, 2], f"Neue Portraits pro Tag: {se['portraits'][-3:]} (auch wenn es als Probe begann)")
    check(n["portraits"] == 6 and n["portraits_admin"] == 1, f"Portraits bei Kunden: 6 (ohne Probe), 1 vom Admin: {n['portraits']}")
    check((n["p_paid"], n["p_unpaid"], n["p_gift"], n["p_invited"]) == (2, 2, 1, 1), "Bezahlt 2 (mit Variante), nicht bezahlt 2, geschenkt 1, eingeladen 1")
    by = {p["head"]: p for p in s["portraits"]}
    check(by["anna-1"]["status"] == "paid" and by["anna-1"]["chf"] == 7 and by["anna-3"]["status"] == "paid" and by["anna-3"]["chf"] is None,
          "Portrait-Liste: Kauf steht beim gekauften Portrait, die Variante gilt als bezahlt")
    check(by["marc-1"]["status"] == "unpaid" and by["geschenk"]["status"] == "gift" and by["freund-1"]["status"] == "invited", "Portrait-Liste: Status stimmt")
    check("anna-2-preview" not in by and "ben-kopf" not in by, "Proben und Portraits vom Admin sind nicht in der Liste")
    check(se["paid"][-2] == 1 and se["chf"][-2] == 7 and s["period"]["chf"] == 7 and n["chf_total"] == 16 and n["payments"] == 2,
          "Einnahmen: CHF 7 gestern, CHF 16 total")
    check(n["orders_open"] == 1, "1 Kauf begonnen, nicht fertig")
    check(se["jobs_portrait"][-3:] == [2, 1, 2] and se["jobs_video"][-2] == 1 and se["jobs_failed"][-2] == 1 and s["period"]["jobs"] == 6,
          f"Aufträge pro Tag nach Art, Fehler getrennt: {se['jobs_portrait'][-3:]}")
    check(n["jobs"] == {"new": 4, "probe": 1, "render": 1, "video": 1, "raster": 0, "3d": 0, "failed": 1}, f"Aufträge total: {n['jobs']}")
    check(se["gpu_usd"][-2:] == [0.24, 0.03] and n["gpu_usd_total"] == 0.47 and n["gpu_usd_admin_total"] == 0.5,
          f"GPU-Kosten pro Tag, der Admin getrennt: {se['gpu_usd'][-2:]} {n['gpu_usd_total']}")
    check((n["gpu_jobs"], n["cpu_jobs"], n["gpu_retry"], n["gpu_usd_per_job"]) == (6, 3, 1, 0.078),
          f"wo gerechnet wurde: {n['gpu_jobs']} GPU, {n['cpu_jobs']} Server, {n['gpu_retry']} Ersatz, {n['gpu_usd_per_job']} USD pro GPU-Auftrag")
    check(edit.ACCOUNTS.usage(now - 3600).get(m_id, {}).get("jobs") == 1 and next(r for r in s["customers"] if r["id"] == m_id)["jobs"] == 1,
          "GPU-Fehler + Ersatz auf dem Server zählt als 1 Auftrag")
    check(n["funnel"] == [3, 3, 2, 1] and n["conversion"] == 33.3, f"Vom Test zum Kauf: {n['funnel']} {n['conversion']}")
    check(n["support"] == {"threads": 1, "messages": 1, "unread": 1} and se["messages"][-1] == 1, "Support: 1 Gespräch, 1 ungelesen")
    row = next(r for r in s["customers"] if r["id"] == a_id)
    check(n["revenue"] == {"CHF": {"total": 7, "month": n["revenue"]["CHF"]["month"], "count": 1},
                           "EUR": {"total": 9, "month": n["revenue"]["EUR"]["month"], "count": 1}}
          and by["anna-1"]["currency"] == "CHF" and row["paid_in"] == {"CHF": 7, "EUR": 9}, f"Einnahmen pro Währung: {n['revenue']}")
    check(row["portraits"] == 3 and row["paid"] == 2 and row["chf"] == 16 and row["jobs"] == 6 and row["gpu_usd"] == 0.44, f"Konto-Zeile von Anna: {row}")
    code, big = ben.json("GET", "/api/stats?days=99999")
    check(code == 200 and len(big["days"]) == 366 and ben.json("GET", "/api/stats?days=x")[0] == 200, "Zeitraum ist begrenzt, Unsinn gibt 30 Tage")

    # ---- deleted account, restart
    check(ben.req("DELETE", f"/api/accounts/{m_id}")[0] == 200, "Konto löschen")
    code, s = ben.json("GET", "/api/stats?days=7")
    check(s["now"]["accounts"] == 3 and s["now"]["deleted"] == 1 and s["series"]["signups_self"][-1] == 2, "Gelöschtes Konto: Registrierung bleibt in den Zahlen")
    st = stats_mod.Stats(data, acc)
    st.seen(a_id)
    check(sum(1 for ln in (data / ".events.jsonl").read_text().splitlines() if '"seen"' in ln and a_id in ln) == 1, "Nach Neustart: kein zweites «aktiv» am selben Tag")
    check(sum(1 for ln in (data / ".events.jsonl").read_text().splitlines() if '"start"' in ln) == 1, "Nach Neustart: kein zweiter Start")
    check(stats_mod.job_kind({"label": "x: Vorschau 9"}) == "raster" and stats_mod.job_kind({"label": "x: neu erstellen (neue Variante)"}) == "render", "Art alter Aufträge aus dem Text")

    # ---- visitors of the web site (lookingportrait/visits.py): country from the IP address, no IP address kept
    vis = edit.STATS.visits
    ip4 = lambda a: int.from_bytes(bytes(int(x) for x in a.split(".")), "big")
    vis.geo.v4 = array.array("I", [0, ip4("1.0.1.0"), ip4("1.0.4.0"), ip4("83.0.0.0"), ip4("84.0.0.0")])
    vis.geo.c4 = ["", "CN", "", "CH", "US"]
    vis.geo.month = "2026-12"
    FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"
    SITE = "https://lookingportrait.com"

    def visit(page, ip, ref="", agent=FIREFOX, origin=SITE, cookie=None, raw=None):
        h = {"Content-Type": "text/plain;charset=UTF-8", "User-Agent": agent, "X-Forwarded-For": ip}
        if origin:
            h["Origin"] = origin
        if cookie:
            h["Cookie"] = cookie
        r = urllib.request.Request(base + "/api/visit", data=raw if raw is not None else json.dumps({"p": page, "r": ref}).encode(), method="POST", headers=h)
        with urllib.request.urlopen(r) as res:
            return res.status

    lines = lambda: [json.loads(x) for x in (data / ".visits.jsonl").read_text().splitlines()] if (data / ".visits.jsonl").exists() else []
    check(visit("/zh/", "1.0.1.5", "https://www.baidu.com/s?wd=geheim") == 204 and len(lines()) == 1, "Besuch von der Webseite: gezählt, Antwort 204")
    first = lines()[0]
    check(first["c"] == "CN" and first["p"] == "/zh/" and first["r"] == "baidu.com" and set(first) == {"t", "c", "p", "v", "r"},
          f"Zeile hat Land, Seite, Herkunft (nur der Name der Seite): {first}")
    visit("/zh/privacy.html", "1.0.1.5", SITE + "/zh/")
    visit("/de/", "83.1.2.3", "https://www.google.com/")
    visit("/", "84.1.2.3")
    visit("/", "9.9.9.9", agent="Mozilla/5.0 (Macintosh) Safari/605")
    raw = (data / ".visits.jsonl").read_text()
    check(len(lines()) == 5 and not any(ip in raw for ip in ("1.0.1.5", "83.1.2.3", "84.1.2.3", "9.9.9.9")) and "geheim" not in raw,
          "5 Aufrufe; keine IP-Adresse und keine Such-Wörter in der Datei")
    check(lines()[0]["v"] == lines()[1]["v"] != lines()[2]["v"], "Gleiche Person am gleichen Tag: gleiche Marke, andere Person: andere Marke")
    n0 = len(lines())
    visit("/", "1.0.1.9", agent="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)")
    visit("/", "1.0.1.9", agent="")
    visit("/", "1.0.1.9", origin="https://boese.example")
    visit("/", "1.0.1.9", origin=None)
    visit("/assets/x.js", "1.0.1.9")
    visit("/../etc/", "1.0.1.9")
    visit("/<script>", "1.0.1.9")
    visit("/", "1.0.1.9", raw=b"kein json")
    visit("/", "1.0.1.9", raw=b"x" * 5000)
    visit("/", "1.0.1.9", cookie="; ".join(f"{c.name}={c.value}" for c in ben.jar))
    check(len(lines()) == n0, "Nicht gezählt: Bot, fremde Seite, kein Absender, keine Seite, Unsinn, der Admin")
    visit("/", "1.0.1.9", cookie="; ".join(f"{c.name}={c.value}" for c in anna.jar))
    check(len(lines()) == n0 + 1, "Eine angemeldete Kundin zählt mit")
    code, s = ben.json("GET", "/api/stats?days=7")
    w, se = s["web"], s["series"]
    check((w["visitors"], w["views"], w["today"], w["china"]) == (5, 6, 5, 2) and se["visitors"][-1] == 5 and se["visitors_cn"][-1] == 2
          and se["visitors_other"][-1] == 3 and se["views"][-1] == 6, f"Besucher heute: {w['visitors']}, Aufrufe {w['views']}, China {w['china']}")
    cs = {c["key"]: (c["visitors"], c["views"]) for c in w["countries"]}
    check(cs == {"CN": (2, 3), "CH": (1, 1), "US": (1, 1), "": (1, 1)} and w["countries"][0]["key"] == "CN", f"Länder: {cs}")
    ls = {c["key"]: c["visitors"] for c in w["langs"]}
    check(ls == {"zh": 1, "de": 1, "en": 3}, f"Sprache der Seite: {ls}")
    src = {c["key"]: c["visitors"] for c in w["sources"]}
    check(src == {"baidu.com": 1, "google.com": 1, "": 3}, f"Woher: nur die erste Seite, eigene Seite zählt nicht als Herkunft: {src}")
    check({c["key"] for c in w["pages"]} == {"/", "/zh/", "/zh/privacy.html", "/de/"} and w["geo"] == "2026-12" and abs(w["start"] - now) < 120, "Seiten, Stand der Länder-Daten, Start")
    salt = json.loads((data / ".visits-salt.json").read_text())
    again = visits_mod.Visits(data, stats_mod.day_of, geo=False)  # restart on the same day
    again.geo = vis.geo
    again.hit("1.0.1.5", FIREFOX, "/zh/")
    check(lines()[-1]["v"] == first["v"], "Nach Neustart am gleichen Tag: gleiche Marke")
    again.hit("1.0.1.5", FIREFOX, "/zh/", now=now + DAY)
    check(lines()[-1]["v"] != first["v"] and json.loads((data / ".visits-salt.json").read_text())["salt"] != salt["salt"],
          "Am nächsten Tag: neues Geheimnis, die gleiche Person hat eine andere Marke")
    for _ in range(visits_mod.MAX_PER_VISITOR + 5):
        again.hit("84.9.9.9", FIREFOX, "/", now=now + DAY)
    check(sum(1 for x in lines() if x["t"] > now + DAY - 5) == 1 + visits_mod.MAX_PER_VISITOR, "Grenze pro Besucher und Tag")
    lines_keep = [x for x in (data / ".visits.jsonl").read_text().splitlines() if json.loads(x)["t"] < now + 3600][:n0 + 1]
    (data / ".visits.jsonl").write_text("\n".join(lines_keep) + "\n")  # the browser test sees today's 6 page views
    vis.day = ""  # read the day again (the second counter wrote a new secret)
    gz = tmp / "geo" / "x.csv.gz"
    gz.parent.mkdir()
    with gzip.open(gz, "wt") as f:
        f.write("0.0.0.0,0.255.255.255,ZZ\n" + "".join(f"{10 + i // 256}.{i % 256}.0.0,{10 + i // 256}.{i % 256}.255.255,{'CN' if i % 2 else 'ch'}\n" for i in range(1200))
                + "::,2000:ffff:ffff:ffff:ffff:ffff:ffff:ffff,ZZ\n2001::,2001:ffff:ffff:ffff:ffff:ffff:ffff:ffff,JP\n240e::,240e:ffff:ffff:ffff:ffff:ffff:ffff:ffff,CN\n")
    g = visits_mod.Geo()
    check(g.load(gz) and [g.country(x) for x in ("10.1.2.3", "10.2.2.3", "0.1.1.1", "240e:1::5", "2001:db8::1", "::ffff:10.1.0.9", "::1", "quatsch", "9.9.9.9")]
          == ["CN", "CH", "", "CN", "JP", "CN", "", "", ""], "Länder-Datei lesen: IPv4, IPv6, unbekannt")

    print(f"\n{check.__globals__['ok_count']} Server-Prüfungen ok")
    if "--no-browser" in sys.argv:
        return
    admin = next(c.value for c in ben.jar if c.name == "lp_session")
    r = subprocess.run(["node", str(ROOT / "tools" / "test_stats.js"), base, admin,
                        *[a.split("=", 1)[1] for a in sys.argv if a.startswith("--shots=")]])
    if r.returncode:
        raise SystemExit("FEHLER im Browser-Test")


if __name__ == "__main__":
    main()
