#!/usr/bin/env python3
"""
Test of the languages of the editor pages (web/i18n.js + web/i18n-en.js, i18n-fr.js …), of the mails and of the ZIP.
Starts the editor server with fake renders (as tools/test_einfach.py), then opens the pages in a real browser.

    python tools/test_i18n.py            (needs: pip install opencv-python-headless pillow; node + playwright)

The browser part lists every German text that is still on an English page: add it to web/i18n-en.js.
"""
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import test_einfach as te  # noqa: E402  (sets the test environment: mail kept in a list, no GPU)
from test_einfach import Client, check, edit, jpeg, wait_jobs  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
import driver7x7.editor_api as dapi  # noqa: E402


def body(msg) -> str:
    return msg.get_body(("plain",)).get_content()


def main():
    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    data.mkdir()
    fake, fakev = tmp / "fake_render.py", tmp / "fake_video.py"
    fake.write_text(te.FAKE_RENDER)
    fakev.write_text(te.FAKE_VIDEO)
    edit.SCRIPTS = {"cpu": str(fake), "gpu": str(fake)}
    dapi.VIDEO_SCRIPT = str(fakev)
    auth = edit.Auth(te.PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    edit.SIGNUP = True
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

    def post_email(email, lang=None, cookie=None):
        c = Client(base)
        c.lang = lang
        if cookie:
            c.op.addheaders.append(("Cookie", cookie))
        return c.req("POST", "/login/email", form={"email": email, "from": "start"})

    # ---- the language script is public, the mails follow the language of the page
    anon = Client(base)
    check(anon.req("GET", "/i18n.js")[0] == 200 and anon.req("GET", "/i18n-en.js")[0] == 200, "i18n.js und i18n-en.js ohne Login")
    check('src="/i18n.js"' in anon.req("GET", "/start")[1], "Seite /start lädt das Sprach-Skript")
    post_email("emma@example.com", "en-GB,en;q=0.9")
    check(mails[-1]["Subject"] == "Welcome to Looking Portrait" and "You can try 3 portraits for free" in body(mails[-1])
          and mails[-1]["Content-Language"] == "en", "Englischer Browser: Willkommens-Mail auf Englisch")
    html = mails[-1].get_body(("html",)).get_content()
    check("Start now" in html and "Does the button not work?" in html and "Portraits that look back" in html
          and "Geht der Knopf" not in html, "HTML-Mail auf Englisch (Knopf, Fusszeile)")
    emma = Client(base)
    tok = body(mails[-1]).split("t=")[1].split()[0]
    check(emma.req("POST", "/login/link", form={"t": tok})[0] == 303, "Emma meldet sich an")
    eu = edit.ACCOUNTS.by_email("emma@example.com")
    check(eu.get("lang") == "en", "Neues Konto merkt sich Englisch")
    post_email("hans@example.ch", "de-CH,de;q=0.9")
    check(mails[-1]["Subject"] == "Willkommen bei Looking Portrait", "Deutscher Browser: Mail auf Deutsch")
    post_email("lea@example.ch", "de-CH", "lp_lang=en")
    check(mails[-1]["Subject"] == "Welcome to Looking Portrait", "Gewählte Sprache (Cookie) gilt vor der Browser-Sprache")
    post_email("emma@example.com", "de-CH")
    check(mails[-1]["Subject"] == "Dein Login für Looking Portrait", "Login-Mail: Sprache der Seite, auf der man ist")
    post_email("nolang@example.com")
    check(mails[-1]["Subject"] == "Welcome to Looking Portrait", "Ohne Angabe einer Sprache: Englisch ist der Standard")
    post_email("emma@example.com", "de-CH", "lp_lang=en")
    check(mails[-1]["Subject"] == "Your login for Looking Portrait" and "valid for" in body(mails[-1]), "Login-Mail auf Englisch")

    # ---- «portrait is ready» in the language of the account; the page's choice updates the account
    photo = jpeg(tmp / "p.jpg").read_bytes()
    code, r = emma.json("POST", "/api/heads?name=Emma&auto=1&device=auto", photo)
    check(code == 200, "Emma: neues Portrait")
    wait_jobs(emma)
    check(mails[-1]["Subject"] == "Your portrait is ready" and "«emma» is ready" in body(mails[-1]), "Fertig-Mail auf Englisch")
    emma.op.addheaders.append(("Cookie", "lp_lang=de; " + "; ".join(f"{c.name}={c.value}" for c in emma.jar)))
    emma.json("GET", "/api/me")
    check(edit.ACCOUNTS.by_email("emma@example.com")["lang"] == "de", "Sprache gewechselt: das Konto merkt es sich")
    emma.op.addheaders.pop()
    edit.ACCOUNTS.update(eu["id"], {"lang": "en"})

    # ---- invitation in a chosen language
    ben = Client(base)
    check(ben.req("POST", "/login", form={"password": te.PW})[0] == 303, "Admin-Login")
    ben.json("POST", "/api/accounts", {"email": "joe@example.com", "name": "Joe"})
    check(mails[-1]["Subject"] == "Invitation to the portrait editor" and "Hello Joe" in body(mails[-1]), "Einladung: Englisch ist der Standard")
    ben.json("POST", "/api/accounts", {"email": "uli@example.ch", "name": "Uli", "lang": "de"})
    check(mails[-1]["Subject"] == "Einladung zum Portrait-Editor", "Einladung auf Deutsch, wenn gewählt")

    # ---- heads for the browser part: one for the admin (full editor), with a share link
    code, r = ben.json("POST", "/api/heads?name=Chef&full=1&device=cpu", photo)
    check(code == 200, "Admin: neues Portrait")
    wait_jobs(ben)
    code, sh = ben.json("POST", "/api/heads/chef/share", {})
    token = (sh.get("url") or "").rstrip("/").split("/")[-1] if isinstance(sh, dict) else ""
    check(code == 200 and bool(token), "Link zum Zeigen")

    # ---- the ZIP and the link preview in the language of the person
    import io
    import re
    import zipfile
    anon.lang = None
    code, raw, _ = anon.req("GET", f"/p/{token}/")
    check("A portrait that looks at you. Open the link" in raw and "das dich anschaut" not in raw, "Demo-Seite: Vorschau-Text für Links ist englisch")
    anon.lang = "de-CH"
    check("Ein Porträt, das dich anschaut. Öffne den Link" in anon.req("GET", f"/p/{token}/")[1], "Demo-Seite, deutscher Browser: Vorschau-Text deutsch")

    def zip_names(lang):
        ben.lang = lang
        req = __import__("urllib.request").request.Request(base + "/api/heads/chef/zip", headers={"Accept-Language": lang} if lang else {})
        z = zipfile.ZipFile(io.BytesIO(ben.op.open(req).read()))
        return z, sorted(n.split("/", 1)[1] for n in z.namelist())
    z, names = zip_names(None)
    check("GUIDE.html" in names and "MADE-WITH.txt" in names and "ANLEITUNG.html" not in names, "ZIP: Anleitung und Notiz mit englischen Namen")
    g = z.read("chef/GUIDE.html").decode()
    words = re.sub(r"<(script|style|pre)[^>]*>.*?</\1>", " ", g, flags=re.S)
    words = re.sub(r"<[^>]+>", " ", words)
    left = re.findall(r"[^.>]*(?:[äöüÄÖÜ]|\b(?:der|die|das|und|nicht|ist|für|mit|oder|wird|auf|dein|deine|du)\b)[^.<]*", words)
    check('<html lang="en">' in g and "How to embed your head" in g and "i18n.js" not in g and not left, "ZIP: Anleitung ist englisch, ohne Skript" + (f" | Rest: {left[:5]}" if left else ""))
    check(z.read("chef/MADE-WITH.txt").decode().startswith("Head: chef"), "ZIP: Notiz auf Englisch")
    z, names = zip_names("de-CH")
    check("ANLEITUNG.html" in names and "GERECHNET-MIT.txt" in names and "So baust du deinen Kopf ein" in z.read("chef/ANLEITUNG.html").decode(), "ZIP, deutscher Browser: wie bisher")
    # ---- the other languages (web/i18n-fr.js …): lists, mails, ZIP, link preview
    from lookingportrait import i18n
    en = i18n.read("en")
    marks = lambda t: sorted(set(re.findall(r"\{\d+\}", t)))
    more = [l for l in i18n.langs() if l not in ("en", "de")]
    check(sorted(more) == ["es", "fr", "it", "ja", "pt", "zh"], f"Weitere Sprachen: {', '.join(more)}")
    for lang in more:
        own = i18n.read(lang)
        old = [k for k in own if k not in en]
        bad = [k for k, v in own.items() if k in en and marks(v) != marks(en[k])]
        check(not old and not bad and len(own) > 0.95 * len(en),
              f"{lang}: {len(own)} von {len(en)} Texten, jeder gehört zu einem englischen Text, {{0}} {{1}} stimmen" + (f" | alt: {old[:3]} falsch: {bad[:3]}" if old or bad else ""))
        if "I18N_LIST" in __import__("os").environ:
            for k in en:
                if k not in own:
                    print(f"      {lang}: bleibt englisch: {en[k][:90]}")
    post_email("luc@example.fr", "fr-FR,fr;q=0.9,en;q=0.5")
    check(mails[-1]["To"] == "luc@example.fr" and mails[-1]["Subject"] == "Bienvenue chez Looking Portrait" and "gratuitement" in body(mails[-1]),
          "Registrierung mit französischem Browser: Mail auf Französisch" + f" ({mails[-1]['Subject']})")
    post_email("yuki@example.jp", "ja")
    check(mails[-1]["Subject"] == "Looking Portrait へようこそ" and "3 つまで無料" in body(mails[-1]), "Registrierung mit japanischem Browser: Mail auf Japanisch" + f" ({mails[-1]['Subject']})")
    post_email("kees@example.nl", "nl-NL")
    check(mails[-1]["Subject"] == "Welcome to Looking Portrait", "Sprache, die wir nicht haben: Mail auf Englisch" + f" ({mails[-1]['Subject']})")
    ben.json("POST", "/api/accounts", {"email": "ana@example.br", "name": "Ana", "lang": "pt"})
    check(mails[-1]["Subject"] == "Convite para o editor de retratos" and "Olá Ana" in body(mails[-1]), "Einladung auf Portugiesisch, wenn gewählt" + f" ({mails[-1]['Subject']})")
    anon.lang = "zh-CN"
    check("一张会看着你的肖像。打开链接并移动鼠标。" in anon.req("GET", f"/p/{token}/")[1], "Demo-Seite, chinesischer Browser: Vorschau-Text chinesisch")
    anon.lang = "de-CH"
    z, names = zip_names("es-ES")
    g = z.read("chef/GUIDE.html").decode()
    check("GUIDE.html" in names and "MADE-WITH.txt" in names and '<html lang="es">' in g and "Cómo insertar tu cabeza" in g and "i18n.js" not in g,
          "ZIP, spanischer Browser: Anleitung auf Spanisch, ohne Skript")
    check(z.read("chef/MADE-WITH.txt").decode().startswith("Cabeza: chef"), "ZIP: Notiz auf Spanisch")
    z, names = zip_names("zh-CN")
    check('<html lang="zh-Hans">' in z.read("chef/GUIDE.html").decode() and "如何嵌入你的头像" in z.read("chef/GUIDE.html").decode(), "ZIP, chinesischer Browser: Anleitung auf Chinesisch")
    ben.lang = "de-CH"
    print(f"\n{check.__globals__['ok_count']} Server-Prüfungen ok")
    if "--no-browser" in sys.argv:
        return
    cookie = next(c.value for c in emma.jar if c.name == "lp_session")
    admin = next(c.value for c in ben.jar if c.name == "lp_session")
    r = subprocess.run(["node", str(ROOT / "tools" / "test_i18n.js"), base, cookie, admin, token,
                        *[a.split("=", 1)[1] for a in sys.argv if a.startswith("--shots=")]])
    if r.returncode:
        raise SystemExit("FEHLER im Browser-Test")


if __name__ == "__main__":
    main()
