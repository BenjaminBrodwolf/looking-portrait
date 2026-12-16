#!/usr/bin/env python3
"""
Editor for the exported portraits: tune the feel live, paint the region that may move, render again,
add new photos, download the export as ZIP.

On your computer:
  python edit.py                # opens http://localhost:8765 with all heads in dist/

On a server (password protected, see Dockerfile.editor):
  EDITOR_PASSWORD=… python edit.py --host 0.0.0.0 --data /data --no-browser

Accounts (lookingportrait/accounts.py): the password login is the admin. The admin invites friends on /web/accounts.html;
they log in with a link by email (SMTP_HOST, SMTP_USER, SMTP_PASSWORD; without SMTP the admin sends the link himself).
Each friend works in data/users/<id>/ and sees only their own heads. PUBLIC_URL = the address in the links.
Support chat (lookingportrait/support.py): «Hilfe» in the editor, the admin answers on /web/support.html.
Numbers for the admin (lookingportrait/stats.py): sign-ups, logins, portraits, payments per day on /web/stats.html.
Anybody can sign up on /start (email link, plan "trial"): 3 free heads at a time (FREE_HEADS) with a watermark; a payment over Payrexx
unlocks a head (lookingportrait/billing.py; PAYREXX_INSTANCE, PAYREXX_API_KEY). SIGNUP=0 turns sign-up off.

Customer files can live in an S3 bucket (lookingportrait/storage.py; S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY,
S3_SECRET_KEY): the disk keeps only what was used lately. Without these values all files stay on the disk.

Saving writes into <dist>/<name>/: manifest.json (values), <name>-mask.png (region), and refreshes
index.html / embed.html / standalone.html.
"""
import argparse
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from driver7x7.editor_api import DriverAPI
from driver7x7 import gpu
from lookingportrait.accounts import ADMIN, Accounts
from lookingportrait.api3d import Api3D
from lookingportrait.billing import WATERMARK, Billing, Refused
from lookingportrait.export import BODY_SCRIPTS, write_pages
from lookingportrait.jobs import Jobs
from lookingportrait.paths import ROOT, WEB
from lookingportrait.stats import Stats
from lookingportrait.support import Support
from lookingportrait import i18n, share, storage

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")
PLAYER_KEYS = {"body", "gaze", "gaze-limit", "breathe", "ease", "damping", "smooth", "reach", "range", "idle", "look-at", "morph", "fade-ms", "blink-every",
               "blink-ms", "blink-double", "smile-on", "smile-max", "smile-in", "smile-out", "face", "video-on", "video-sound", "react", "look-here"}


def clean_player(data) -> dict:
    """The player values the editors may save. "look-here" is a CSS selector typed by the customer: a short text, or left out."""
    player = {k: v for k, v in (data or {}).items() if k in PLAYER_KEYS}
    sel = player.pop("look-here", None)
    if isinstance(sel, str) and sel.strip():
        player["look-here"] = " ".join(sel.split())[:200]
    return player

SCRIPTS = {"cpu": "generate.py", "gpu": "lookingportrait/gpu_generate.py"}
RENDER_KEYS = {"yaw", "pitch", "pitch_up", "eye_x", "eye_y", "smile", "smile_open", "eyes", "grid", "size", "quality", "head", "body",
               "expressions"}
MAX_BODY = 60 * 1024 * 1024
PHOTO_TYPES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp"}
SESSION_DAYS = 30
PRO_PAGES = {"editor.html", "driver.html", "3d.html"}  # the full editor; other accounts get web/einfach.html
ADMIN_PAGES = {"support.html", "stats.html"}  # the admin answers the support chat there and sees the numbers
ACCOUNTS: Accounts = None  # set in main()
BILLING: Billing = None  # set in main(): free trial and payment (lookingportrait/billing.py)
SUPPORT: Support = None  # set in make_handler(): the support chat (lookingportrait/support.py)
SIGNUP = os.environ.get("SIGNUP", "1") != "0"  # anybody may make a trial account with an email (needs SMTP_*)
# The public web site tells this server about each page view (POST /api/visit, lookingportrait/visits.py).
SITE_ORIGINS = {o.strip().rstrip("/") for o in (os.environ.get("SITE_ORIGINS") or "https://lookingportrait.com,https://www.lookingportrait.com").split(",") if o.strip()}
GEO = False  # fetch the country data (DB-IP) in the background: on when the server starts for real, off in tests
SIGNUP_MAX_DAY = int(os.environ.get("SIGNUP_MAX_DAY") or 200)  # sign-up mails per day, against misuse
PUBLIC_URL = ""  # set in main(): the editor's address in emailed links


JOBS: Jobs = None  # set in main()
POOL: gpu.Pool = None


class Settings:
    """Editor settings kept on the server (data/.editor-settings.json): how the GPU is used."""
    DEFAULT = {"gpu_keep_min": 5, "gpu_max": 1}
    path: Path | None = None

    @classmethod
    def load(cls) -> dict:
        try:
            return {**cls.DEFAULT, **json.loads(cls.path.read_text())}
        except (OSError, ValueError, AttributeError):
            return dict(cls.DEFAULT)

    @classmethod
    def save(cls, data: dict) -> dict:
        s = cls.load()
        if "gpu_keep_min" in data:
            s["gpu_keep_min"] = max(0, min(30, int(float(data["gpu_keep_min"]))))
        if "gpu_max" in data:
            s["gpu_max"] = max(1, min(4, int(float(data["gpu_max"]))))
        if cls.path:
            cls.path.write_text(json.dumps(s))
        cls.apply(s)
        return s

    @classmethod
    def apply(cls, s: dict):
        if POOL:
            POOL.keep_s, POOL.max_pods = s["gpu_keep_min"] * 60, s["gpu_max"]
        if JOBS:
            JOBS.pump()


class Auth:
    """One shared password. A signed cookie keeps you logged in for 30 days."""

    def __init__(self, password: str | None, secret_file: Path | None):
        self.password = password
        secret = None
        if password and secret_file:
            if secret_file.exists():
                secret = secret_file.read_bytes()
            else:
                secret = secrets.token_bytes(32)
                secret_file.write_bytes(secret)
        self.secret = secret or secrets.token_bytes(32)
        # changing the password logs everyone out
        self.key = hashlib.sha256((secret or secrets.token_bytes(32)) + (password or "").encode()).digest()
        self.fails: dict[str, list[float]] = {}

    @property
    def on(self):
        return bool(self.password)

    def token(self) -> str:
        exp = str(int(time.time()) + SESSION_DAYS * 86400)
        return exp + "." + hmac.new(self.key, exp.encode(), hashlib.sha256).hexdigest()

    def valid(self, cookie_header: str | None) -> bool:
        if not self.on:
            return True
        m = re.search(r"(?:^|;\s*)lp_session=([0-9]+)\.([0-9a-f]{64})", cookie_header or "")
        if not m or int(m[1]) < time.time():
            return False
        return hmac.compare_digest(m[2], hmac.new(self.key, m[1].encode(), hashlib.sha256).hexdigest())

    def check(self, ip: str, password: str) -> bool | None:
        """True = ok, False = wrong, None = too many tries (wait)."""
        now = time.time()
        recent = [t for t in self.fails.get(ip, []) if now - t < 600]
        self.fails[ip] = recent
        if len(recent) >= 8:
            return None
        if hmac.compare_digest(password.encode(), self.password.encode()):
            self.fails.pop(ip, None)
            return True
        recent.append(now)
        time.sleep(1)
        return False


LOGIN = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Portrait-Editor</title>
<script src="/i18n.js"></script>
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><script src="/favicon.js" defer></script>
<style>
:root{--bg:#f3f2ee;--panel:#fff;--ink:#1c1f1d;--muted:#646b67;--line:#dedcd5;--accent:#5b3fd1;--accent-ink:#fff;--bad:#a3261b;--ok:#1f7a4a}
@media (prefers-color-scheme:dark){:root{--bg:#141615;--panel:#1d201e;--ink:#eceeeb;--muted:#c3c9c5;--line:#3a403c;--accent:#b7a6ff;--accent-ink:#140d33;--bad:#ff8a7a;--ok:#6fd49a}}
*{box-sizing:border-box}html,body{margin:0;min-height:100%;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
body{display:grid;place-items:center;padding:16px;min-height:100vh}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:28px;width:min(380px,100%);display:grid;gap:14px}
form{display:grid;gap:12px}
h1{margin:0;font-size:1.2rem}p{margin:0;color:var(--ink);font-size:.95rem}p.small{color:var(--muted);font-size:.85rem}
a{color:var(--accent);font-weight:600;text-underline-offset:2px}input::placeholder{color:var(--muted);opacity:.8}
input{font:inherit;padding:.65rem .75rem;border:1px solid var(--line);border-radius:9px;background:var(--bg);color:var(--ink)}
button{font:inherit;font-weight:650;padding:.7rem;border:0;border-radius:9px;background:var(--accent);color:var(--accent-ink);cursor:pointer}
details summary{cursor:pointer;color:var(--muted);font-size:.88rem}details form{margin-top:10px}
.err{color:var(--bad)}.ok{color:var(--ok)}
</style></head><body><div class="card"><h1>Portrait-Editor</h1>{body}</div></body></html>"""

LOGIN_FORMS = """{msg}
<form method="post" action="/login/email"><p>Gib deine E-Mail-Adresse ein. Du bekommst einen Link zum Anmelden.</p>
<input type="email" name="email" autocomplete="email" required aria-label="E-Mail-Adresse" placeholder="du@beispiel.ch" {af1}>
<input type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px">
<button>Link senden</button></form>{new}
<details {open}><summary>Mit Passwort anmelden (Admin)</summary>
<form method="post" action="/login"><input type="password" name="password" autocomplete="current-password" required aria-label="Passwort" {af2}>
<button>Anmelden</button></form></details>"""


def esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


START = """<p>Mach aus einem Foto ein Portrait, das der Maus nachschaut. <b>Du kannst 3 Portraits gratis testen.</b>
Du brauchst kein Passwort und keine Kreditkarte.</p>
<form method="post" action="/login/email"><input type="hidden" name="from" value="start">
<input type="email" name="email" autocomplete="email" required aria-label="E-Mail-Adresse" placeholder="du@beispiel.ch" autofocus>
<input type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px">
<button>Gratis testen</button></form>
<p>Wir schicken dir einen Link. Mit dem Link bist du drin. Hast du schon ein Konto? Dann geht es genau gleich.</p>
<p class="small">Mit der Anmeldung akzeptierst du die <a href="https://lookingportrait.com/de/agb.html" target="_blank" rel="noopener">AGB</a>
und die <a href="https://lookingportrait.com/de/datenschutz.html" target="_blank" rel="noopener">Datenschutzerklärung</a>.
Lade nur Fotos hoch, die du verwenden darfst. Deine Fotos siehst nur du.
Fragen: <a href="mailto:hello@lookingportrait.com">hello@lookingportrait.com</a></p>"""


def signup_on() -> bool:
    return SIGNUP and ACCOUNTS.mail.on


def login_page(msg="", pw_first=False) -> str:
    new = '<p>Neu hier? <a href="/start">Gratis testen</a></p>' if signup_on() else ""
    body = LOGIN_FORMS.replace("{msg}", msg).replace("{new}", new).replace("{open}", "open" if pw_first else "") \
        .replace("{af1}", "" if pw_first else "autofocus").replace("{af2}", "autofocus" if pw_first else "")
    return LOGIN.replace("{body}", body)


class OwnerJobs:
    """The job queue as one account sees it: new jobs belong to it, the page status shows its own jobs."""

    def __init__(self, jobs, owner, admin=False):
        self.jobs, self.owner, self.admin = jobs, owner, admin

    def add(self, *a, **k):
        if why := self.refused():
            raise Refused(why)
        return self.jobs.add(*a, owner=self.owner, **k)

    # free trial (lookingportrait/billing.py): limits of the account these jobs belong to
    def account(self):
        return None if self.owner == ADMIN or not ACCOUNTS else ACCOUNTS.user(self.owner)

    def active(self) -> list[dict]:
        return [j for j in self.jobs.list(self.owner)["jobs"] if j["state"] in ("queued", "running")]

    def refused(self):
        """Why this account may not start one more job (None = ok). The admin working in a friend's folder always may."""
        return None if self.admin or not BILLING else BILLING.job_refused(self.account(), len(self.active()))

    def watermark(self, photo) -> str:
        """The text a video from this photo gets (empty = none)."""
        u = self.account()
        if not BILLING or not u or BILLING.photo_paid(u, ACCOUNTS.space(u["id"]) / "dist", photo):
            return ""
        return WATERMARK

    @property
    def video_only(self) -> bool:
        u = self.account()
        return bool(BILLING and BILLING.limited(u) and not u.get("pro") and not self.admin)

    def legacy(self, page=None):
        return self.jobs.legacy(page, self.owner)

    def gpu_refused(self):
        return None if self.admin or not ACCOUNTS else ACCOUNTS.gpu_refused(self.owner)


STARTED = time.time()


def versions() -> dict:
    """Package versions of this server (to compare with a GPU pod: both should render the same)."""
    from importlib.metadata import PackageNotFoundError, version
    out = {}
    for p in ("mediapipe", "opencv-python", "opencv-python-headless", "numpy", "scipy", "scikit-image", "torch"):
        try:
            out[p] = version(p)
        except PackageNotFoundError:
            pass
    return out


def machine() -> dict:
    """Memory of the machine and the container, to see why a render stopped."""
    info = {"up_s": int(time.time() - STARTED)}
    try:
        mem = dict(l.split(":", 1) for l in Path("/proc/meminfo").read_text().splitlines())
        info["mem_total_mb"] = int(mem["MemTotal"].split()[0]) // 1024
        info["mem_free_mb"] = int(mem["MemAvailable"].split()[0]) // 1024
    except (OSError, KeyError, ValueError):
        pass
    for f, k in (("/sys/fs/cgroup/memory.max", "limit"), ("/sys/fs/cgroup/memory.events", "events"),
                 ("/sys/fs/cgroup/memory.peak", "peak")):
        try:
            info["cgroup_" + k] = Path(f).read_text().strip()
        except OSError:
            pass
    return info


def make_handler(data: Path, auth: Auth):
    global BILLING, SUPPORT, STATS
    if BILLING is None or BILLING.accounts is not ACCOUNTS:
        BILLING = Billing(data, ACCOUNTS)
    SUPPORT = support = Support(data, ACCOUNTS)
    STATS = stats = Stats(data, ACCOUNTS, BILLING, support, geo=GEO)  # numbers for the admin (web/stats.html)
    shares = share.Shares(data)  # public demo links of all accounts (paths relative to data)
    drivers: dict[Path, DriverAPI] = {}

    def driver_for(space: Path) -> DriverAPI:
        if space not in drivers:
            drivers[space] = DriverAPI(space)
        return drivers[space]

    class H(BaseHTTPRequestHandler):
        server_version = "looking-portrait-editor"

        def log_message(self, fmt, *args):  # quiet
            pass

        # ---- helpers
        def end_headers(self):  # the editor and its share pages must never show up in search engines
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            super().end_headers()

        def send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
            if isinstance(body, str):
                body = body.encode()
            headers = dict(headers or {})
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", headers.pop("Cache-Control", "no-store"))
            if not headers.pop("frame_ok", False):
                self.send_header("X-Frame-Options", "SAMEORIGIN")  # the 7×7 page shows its demo in an iframe
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def redirect(self, to, headers=None):
            self.send_response(303)
            self.send_header("Location", to)
            self.send_header("Content-Length", "0")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()

        def json(self, obj, code=200):
            self.send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

        def body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("zu gross")
            return self.rfile.read(n)

        def visit(self):
            """Count one page view of the web site. Only from our own web site, never the admin. Always the same answer."""
            origin = (self.headers.get("Origin") or "").rstrip("/")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                msg = json.loads(self.rfile.read(n)) if 0 < n <= 1000 else None
            except ValueError:
                msg = None
            if origin in SITE_ORIGINS and isinstance(msg, dict) and isinstance(msg.get("p"), str):
                me = self.who()
                if not (me and me["role"] == "admin"):
                    ref = msg.get("r") if isinstance(msg.get("r"), str) else ""
                    stats.visits.hit(self.ip(), self.headers.get("User-Agent") or "", msg["p"], ref)
            self.send(204)

        def ip(self):
            return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

        def https(self):
            return self.headers.get("X-Forwarded-Proto") == "https"

        def same_origin(self) -> bool:
            # block other web pages from writing (they could post to this server)
            origin = self.headers.get("Origin")
            return origin is None or urlparse(origin).netloc == self.headers.get("Host")

        def who(self) -> dict | None:
            """The logged-in account: the password login (or no password at all: local) is the admin."""
            cookie = self.headers.get("Cookie")
            if auth.valid(cookie):
                return ACCOUNTS.user(ADMIN)
            return ACCOUNTS.from_cookie(cookie)

        def allowed(self) -> bool:
            """Logged in? Then set the account and its folders. If not, answer (login page or 401) and return False."""
            me = self.who()
            if not me:
                if self.path.startswith("/api/") or self.command != "GET":
                    self.send(401, "Bitte neu anmelden.")
                else:
                    self.redirect("/login")
                return False
            self.me, self.admin, self.viewing = me, me["role"] == "admin", None
            stats.seen(me["id"])
            if me["id"] != ADMIN and "lp_lang=" in (self.headers.get("Cookie") or "") and me.get("lang", "de") != self.lang():
                ACCOUNTS.update(me["id"], {"lang": self.lang()})  # the mails («Dein Portrait ist fertig») use it
            owner = ADMIN if self.admin else me["id"]
            if self.admin:  # the admin can work in a friend's folder («Ansehen als»)
                m = re.search(r"(?:^|;\s*)lp_as=([0-9a-f]{12})", self.headers.get("Cookie") or "")
                u = ACCOUNTS.user(m[1]) if m else None
                if u and u["role"] != "admin":
                    self.viewing, owner = u, u["id"]
            self.owner = owner
            space = data if owner == ADMIN else ACCOUNTS.space(owner)
            self.dist, self.work, self.fotos = space / "dist", space / "work", space / "fotos"
            self.dist.mkdir(parents=True, exist_ok=True)
            self.driver = driver_for(space)
            self.api3d = Api3D(space)  # 3D variant (web/3d.html), own folder dist3d/
            self.jobs = OwnerJobs(JOBS, owner, self.admin)
            return True

        def pro(self) -> bool:
            """May use the full editor: the admin, and accounts with «Profi-Modus» on."""
            return self.admin or bool(self.me.get("pro"))

        def me_info(self) -> dict:
            u = self.me
            o = {"id": u["id"], "email": u["email"], "name": u["name"], "admin": self.admin, "auth": auth.on,
                 "pro": self.admin or bool(u.get("pro")), "mail": ACCOUNTS.mail.on and bool(u["email"]),
                 "viewing": {"id": self.viewing["id"], "email": self.viewing["email"], "name": self.viewing["name"]}
                 if self.viewing else None}
            if not self.admin:
                o["gpu"] = {"allowed": u["gpu"], "limit_usd": u["gpu_limit_usd"],
                            "month_usd": ACCOUNTS.month_gpu_usd(u["id"])}
            o["billing"] = BILLING.info(self.account(), self.dist)  # free trial and payment (web/konto.js)
            return o

        def account(self) -> dict:
            """The account whose heads are shown: the logged-in one, or the one the admin looks at."""
            return self.viewing or self.me

        def paid(self, d: Path, man: dict | None = None) -> bool:
            if man is None:
                man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            return BILLING.head_paid(self.account(), d.name, man.get("variant_of"))

        def lang(self) -> str:
            """The language of the person: what the page chose (cookie lp_lang, web/i18n.js), else the browser's."""
            m = re.search(r"(?:^|;\s*)lp_lang=([a-z]{2})", self.headers.get("Cookie") or "")
            if m and m[1] in i18n.langs():
                return m[1]
            return i18n.from_browser(self.headers.get("Accept-Language"))  # English is the default

        def currency(self) -> str | None:
            """The currency the person chose on the page (cookie lp_cur, web/i18n.js). None = no choice yet."""
            m = re.search(r"(?:^|;\s*)lp_cur=(CHF|EUR|USD)\b", self.headers.get("Cookie") or "")
            return m[1] if m else None

        def base_url(self) -> str:
            return PUBLIC_URL or f"http://{self.headers.get('Host') or 'localhost'}"

        def form(self) -> dict:
            try:
                return {k: v[0] for k, v in parse_qs(self.body().decode(errors="replace")).items()}
            except ValueError:
                return {}

        def set_session(self, uid: str, to="/"):
            cookie = (f"lp_session={ACCOUNTS.session(uid, SESSION_DAYS)}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; "
                      "SameSite=Lax" + ("; Secure" if self.https() else ""))
            self.redirect(to, {"Set-Cookie": cookie})

        def page(self, code, body):
            self.send(code, LOGIN.replace("{body}", body), "text/html; charset=utf-8")

        def head_dir(self, name):
            if not NAME.match(name or ""):
                return None
            d = self.dist / name
            if not (d / "manifest.json").is_file():
                return None
            storage.ensure(d)  # files that live only in the bucket come back (lookingportrait/storage.py)
            return d

        def file(self, base: Path, rel: str):
            p = (base / rel).resolve()
            if base.resolve() not in p.parents or not p.is_file():
                return self.send(404, "nicht gefunden")
            if not storage.ensure(p):
                return self.send(503, "Die Datei wird gerade geholt. Bitte gleich nochmals versuchen.", headers={"Retry-After": "5"})
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            if p.suffix == ".webp":
                ctype = "image/webp"
            if ctype.startswith("video/"):  # videos: answer byte ranges, so the browser can seek, and never load them whole
                return self.video(p, ctype)
            self.send(200, p.read_bytes(), ctype)

        def video(self, p: Path, ctype: str, cache: str = "no-store"):
            size = p.stat().st_size
            a, b = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
            part = bool(m and (m[1] or m[2]))
            if part:
                if m[1]:
                    a, b = int(m[1]), min(size - 1, int(m[2])) if m[2] else size - 1
                else:
                    a = max(0, size - int(m[2]))
                if a > b or a >= size:
                    return self.send(416, "", headers={"Content-Range": f"bytes */{size}"})
            self.send_response(206 if part else 200)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(b - a + 1)), ("Accept-Ranges", "bytes"),
                         ("Cache-Control", cache), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin")):
                self.send_header(k, v)
            if part:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                with open(p, "rb") as f:
                    f.seek(a)
                    left = b - a + 1
                    while left > 0:
                        chunk = f.read(min(left, 1 << 18))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser stopped the download (normal when seeking)

        # ---- routes
        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            if path == "/healthz":
                return self.send(200, "ok")
            if re.fullmatch(r"/i18n(-[a-z]{2})?\.js", path) and (WEB / path[1:]).is_file():  # the language script and lists, also for the pages without login
                return self.send(200, (WEB / path[1:]).read_bytes(), "text/javascript; charset=utf-8", {"Cache-Control": "no-cache"})
            if path in ("/favicon.svg", "/favicon.ico", "/favicon.js"):  # the tab icon, also for the pages without login
                js = path.endswith(".js")
                return self.send(200, (WEB / ("favicon.js" if js else "favicon.svg")).read_bytes(),
                                 "text/javascript; charset=utf-8" if js else "image/svg+xml", {"Cache-Control": "max-age=3600"})
            if path == "/login":
                if not auth.on:
                    return self.redirect("/")
                pw = parse_qs(urlparse(self.path).query).get("pw", [""])[0] == "1"
                return self.send(200, login_page(pw_first=pw), "text/html; charset=utf-8")
            if path == "/login/link":
                tok = parse_qs(urlparse(self.path).query).get("t", [""])[0]
                u = ACCOUNTS.peek(tok)
                if not u:
                    return self.page(410, '<p class="err">Dieser Link gilt nicht mehr (schon benutzt oder zu alt).</p>'
                                          '<p><a href="/login">Neuen Link anfordern</a></p>')
                # a button, not an automatic login: mail programs open links to check them, that must not use it up
                return self.page(200, f'<p>Anmelden als <b>{esc(u["email"])}</b></p><form method="post" action="/login/link">'
                                      f'<input type="hidden" name="t" value="{esc(tok)}"><button autofocus>Anmelden</button></form>')
            if path == "/start":  # sign up yourself: the same email link as the login
                if not signup_on():
                    return self.redirect("/login")
                return self.send(200, LOGIN.replace("{body}", START).replace("<h1>Portrait-Editor</h1>", "<h1>Looking Portrait testen</h1>"),
                                 "text/html; charset=utf-8")
            if path == "/pay/back":  # the person comes back from the payment page
                return self.pay_back(parse_qs(urlparse(self.path).query))
            if path == "/logout":
                return self.redirect("/login", {"Set-Cookie": "lp_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"})
            if path.startswith("/p/") or path == "/anleitung":  # public demo links: no login
                return self.public(path)
            if not self.allowed():
                return
            if path == "/api/me":
                return self.json(self.me_info())
            if path == "/api/accounts":
                return self.accounts_list() if self.admin else self.send(403, "nur für den Admin")
            if path.startswith("/api/support"):
                return self.support_get(path)
            if path == "/api/stats":  # numbers for the admin (web/stats.html)
                if not self.admin:
                    return self.send(403, "nur für den Admin")
                try:
                    days = int(parse_qs(urlparse(self.path).query).get("days", ["30"])[0])
                except ValueError:
                    days = 30
                return self.json(stats.report(days))
            if path in ("/", "/editor", "/editor/"):
                head = parse_qs(urlparse(self.path).query).get("head", [""])[0]
                # customers land in the light editor; the admin and «Profi» accounts in the full one
                page = "editor.html" if self.pro() or path != "/" else "einfach.html"
                self.redirect(f"/web/{page}" + ("?head=" + head if NAME.match(head) else ""))
            elif self.driver.get(self, path):
                pass
            elif self.api3d.get(self, path):
                pass
            elif path.startswith("/web/"):
                if (path[5:] in PRO_PAGES and not self.pro()) or (path[5:] in ADMIN_PAGES and not self.admin):
                    return self.redirect("/web/einfach.html")
                self.file(WEB, path[5:])
            elif path.startswith("/dist/"):
                self.file(self.dist, path[6:])
            elif path == "/api/heads":
                names = sorted(p.parent.name for p in self.dist.glob("*/manifest.json") if NAME.match(p.parent.name))
                self.json(names)
            elif path == "/api/heads/info":  # every head with what the editor lists: variant of, last render
                self.json([self.head_info(p.parent) for p in sorted(self.dist.glob("*/manifest.json")) if NAME.match(p.parent.name)])
            elif path == "/api/info":
                self.json({"auth": auth.on, "cpus": os.cpu_count(), **(machine() if self.admin else {}),
                           **({"versions": versions(), "s3": storage.STORE.status()} if self.admin else {})})
            elif path == "/api/render":
                page = parse_qs(urlparse(self.path).query).get("page", [None])[0]
                self.json(self.jobs.legacy(page))
            elif path == "/api/jobs":
                d = JOBS.list(None if self.admin else self.owner)
                if self.admin:
                    names = {u["id"]: u["name"] or u["email"] for u in self.all_users()}
                    for j in d["jobs"]:
                        j["owner_name"] = names.get(j["owner"], "") if j["owner"] != ADMIN else ""
                else:
                    d["gpu"] = {k: v for k, v in d["gpu"].items() if k not in ("spent_usd",)}
                d["me"] = self.me_info()
                self.json(d)
            elif (m := re.match(r"^/api/jobs/([0-9-]+)$", path)) and (t := JOBS.get(m[1])) and (self.admin or t.owner == self.owner):
                self.json({**t.public(log=True), "ahead": JOBS.ahead(t)})
            elif path == "/api/settings":
                self.json(Settings.load())
            elif (m := re.match(r"^/api/heads/([^/]+)/zip$", path)) and (d := self.head_dir(m[1])):
                if not self.paid(d):
                    return self.send(402, "Den ZIP gibt es nach dem Freischalten.")
                t = shares.token(d)
                self.send(200, share.zip_export(d, m[1], t and self.share_url(t), self.lang()), "application/zip",
                          {"Content-Disposition": f'attachment; filename="{m[1]}.zip"'})
            elif (m := re.match(r"^/api/heads/([^/]+)/share$", path)) and (d := self.head_dir(m[1])):
                t = shares.token(d)
                self.json(self.share_info(d, t))
            else:
                self.send(404, "nicht gefunden")

        def do_HEAD(self):
            self.do_GET()

        def share_url(self, token):
            if PUBLIC_URL:
                return f"{PUBLIC_URL}/p/{token}/"
            host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "localhost"
            return f"{'https' if self.https() else 'http'}://{host}/p/{token}/"

        def share_info(self, d: Path, token) -> dict:
            """The demo link of a head and the two lines of HTML that show it on another web page (None = no link yet)."""
            man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            paid = self.paid(d, man)  # free trial: the link works (with a watermark), the code comes with the payment
            if not token:
                return {"url": None, "code": None, "paid": paid}
            url = self.share_url(token)
            return {"url": url, "code": share.snippets(d.name, man, url)["hosted"] if paid else None, "paid": paid}

        def pay_back(self, q):
            oid, why = q.get("o", [""])[0], q.get("r", [""])[0]
            o = BILLING.order(oid)
            if not o:
                return self.page(404, '<p class="err">Diese Bestellung kennen wir nicht.</p><p><a href="/">Zum Editor</a></p>')
            to = f"/web/einfach.html?pay={{}}#fertig={o['head']}"
            if why in ("failed", "cancel") and o["state"] != "paid":
                return self.redirect(to.format(why))
            return self.redirect(to.format("ok" if BILLING.confirm(oid) else "wait"))

        def pay_hook(self):
            """Payrexx tells us that something was paid (webhook). No login: the call is checked in billing.py."""
            try:
                raw = self.body()
            except ValueError:
                return self.send(413, "zu gross")
            if not BILLING.on:
                return self.send(404, "nicht eingerichtet")
            done = BILLING.hook(raw, self.headers.get("X-Webhook-Signature"))
            return self.send(403, "falsche Signatur") if done is None else self.send(200, "ok")

        def buy(self, name, d):
            u = self.account()
            if not BILLING.limited(u) or self.paid(d):
                return self.json({"paid": True})
            if name.endswith("-preview"):
                return self.send(400, "Ein Schnelltest lässt sich nicht freischalten.")
            try:
                body = json.loads(self.body() or b"{}")
                pack, cur = bool(body.get("pack")), body.get("currency")
            except (ValueError, AttributeError):
                pack, cur = False, None
            if not isinstance(cur, str) or cur.upper() not in BILLING.currencies:
                cur = self.currency()
            if BILLING.use_credit(u, name):  # a portrait of the team pack is left: no payment page
                return self.json({"paid": True, "credits": int((ACCOUNTS.user(u["id"]) or {}).get("credits") or 0)})
            try:
                return self.json({"paid": False, "link": BILLING.buy(u, name, self.base_url(), self.lang(), pack=pack, currency=cur)})
            except RuntimeError as e:
                print("Payrexx-Fehler:", e, flush=True)
                return self.send(502, "Die Bezahl-Seite ist gerade nicht erreichbar. Bitte später nochmals versuchen.")

        def public(self, path):
            """Demo link of one head (no login): page, its files with CORS, ZIP. And the guide."""
            if path == "/anleitung":
                return self.send(200, share.guide(), "text/html; charset=utf-8", {"Cache-Control": "public, max-age=300"})
            m = re.match(r"^/p/([^/]+)(/(.*))?$", path)
            d = shares.head(m[1]) if m else None
            if not d:
                return self.send(404, "Diesen Demo-Link gibt es nicht (mehr).")
            if m[2] is None:
                return self.redirect(f"/p/{m[1]}/")
            f = m[3]
            man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            paid = BILLING.dir_paid(d)  # free trial: the page has a watermark and other web pages cannot load the files
            cors = {"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=300", "frame_ok": True} if paid \
                else {"Cache-Control": "no-cache"}
            if f == "":
                return self.send(200, share.demo_page(man, m[1], self.share_url(m[1]), paid=paid, lang=self.lang()), "text/html; charset=utf-8",
                                 {"Cache-Control": "no-cache", "frame_ok": paid})
            if f == "manifest.json":
                return self.send(200, json.dumps(share.public_manifest(man), ensure_ascii=False),
                                 "application/json; charset=utf-8", cors)
            if f in ("looking-portrait.js", *BODY_SCRIPTS):  # always the newest script
                return self.send(200, (WEB / f).read_bytes(), "text/javascript; charset=utf-8", cors)
            if f == f"{d.name}.zip":
                if not paid:
                    return self.send(402, "Den ZIP gibt es nach dem Freischalten.")
                storage.ensure(d)
                return self.send(200, share.zip_export(d, d.name, self.share_url(m[1]), self.lang()), "application/zip",
                                 {"Content-Disposition": f'attachment; filename="{d.name}.zip"'})
            if f == "vorschau.jpg":
                storage.ensure(d)
                return self.send(200, share.preview_image(d, man), "image/jpeg", cors)
            if f in share.public_files(man) and (d / f).is_file():
                if not storage.ensure(d / f):
                    return self.send(503, "Die Datei wird gerade geholt. Bitte gleich nochmals versuchen.", headers={"Retry-After": "5"})
                if Path(f).suffix in (".mp4", ".webm"):  # the video it plays on a trigger: with byte ranges (Safari needs them)
                    return self.video(d / f, "video/mp4" if f.endswith(".mp4") else "video/webm", cors["Cache-Control"])
                ctype = {".png": "image/png", ".json": "application/json; charset=utf-8"}.get(Path(f).suffix, "image/webp")
                return self.send(200, (d / f).read_bytes(), ctype, cors)
            self.send(404, "nicht gefunden")

        def route(self):
            m = re.match(r"^/api/heads/([^/]+)/(manifest|mask|render|variant|rename|video)$", unquote(urlparse(self.path).path))
            if not m:
                return None, None, None
            return m[1], m[2], self.head_dir(m[1])

        def do_POST(self):
            try:
                self.post()
            except Refused as e:  # a limit of the free trial
                self.send(402, str(e))

        def post(self):
            path = urlparse(self.path).path
            if path == "/pay/hook":
                return self.pay_hook()
            if path == "/api/visit":  # a page of the public web site was opened (no login, see lookingportrait/visits.py)
                return self.visit()
            if path == "/login" and auth.on:
                pw = self.form().get("password", "")
                ok = auth.check(self.ip(), pw)
                if ok:
                    stats.log("login", ADMIN)
                    cookie = (f"lp_session={auth.token()}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict"
                              + ("; Secure" if self.https() else ""))
                    return self.redirect("/", {"Set-Cookie": cookie})
                msg = "Zu viele Versuche. Bitte 10 Minuten warten." if ok is None else "Falsches Passwort."
                return self.send(401 if ok is False else 429, login_page(f'<p class="err">{msg}</p>', pw_first=True),
                                 "text/html; charset=utf-8")
            if path == "/login/email" and auth.on:
                return self.login_email()
            if path == "/login/link" and auth.on:
                tok = self.form().get("t", "")
                new = (ACCOUNTS.peek(tok) or {}).get("new")  # first click of a sign-up link
                u = ACCOUNTS.use(tok)
                if u:
                    if new:
                        stats.log("signup", u["id"], kind="signup")
                    stats.log("login", u["id"])
                if not u:
                    return self.page(410, '<p class="err">Dieser Link gilt nicht mehr (schon benutzt oder zu alt).</p>'
                                          '<p><a href="/login">Neuen Link anfordern</a></p>')
                return self.set_session(u["id"])
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
            if not self.allowed():
                return
            if path.startswith("/api/accounts") or path == "/api/view":
                return self.accounts_post(path) if self.admin else self.send(403, "nur für den Admin")
            if path.startswith("/api/support"):
                return self.support_post(path)
            if path in ("/api/gpu/off", "/api/settings") and not self.admin:
                return self.send(403, "nur für den Admin")
            if path == "/api/heads":
                return self.new_head()
            if path == "/api/photo-check":  # light editor: look at the photo before the long render
                try:
                    img = self.body()
                except ValueError:
                    return self.send(413, "Foto zu gross (max. 60 MB).")
                from lookingportrait import photocheck
                return self.json(photocheck.check(img))
            if path == "/api/render/stop":
                try:
                    tid = json.loads(self.body() or b"{}").get("id")
                except ValueError:
                    tid = None
                if not tid and not self.admin:  # «stop the newest running one»: only your own
                    tid = next((j["id"] for j in JOBS.list(self.owner)["jobs"] if j["state"] == "running"), None)
                t = JOBS.get(tid) if tid else None
                if t and not self.admin and t.owner != self.owner:
                    return self.send(403, "nicht deine Rechnung")
                return self.json({"stopped": JOBS.stop(tid) if (tid or self.admin) else False})
            if m := re.match(r"^/api/jobs/([0-9-]+)/stop$", path):
                t = JOBS.get(m[1])
                if t and not self.admin and t.owner != self.owner:
                    return self.send(403, "nicht deine Rechnung")
                return self.json({"stopped": JOBS.stop(m[1])})
            if path == "/api/gpu/off":
                POOL.shutdown_idle()
                return self.json(POOL.status())
            if path == "/api/settings":
                try:
                    return self.json(Settings.save(json.loads(self.body() or b"{}")))
                except (ValueError, TypeError):
                    return self.send(400, "ungültige Einstellung")
            if self.driver.post(self, path, self.jobs):
                return
            if self.api3d.post(self, path):
                return
            if (m := re.match(r"^/api/heads/([^/]+)/share$", path)) and (d := self.head_dir(m[1])):
                return self.json(self.share_info(d, shares.create(d)))
            if (m := re.match(r"^/api/heads/([^/]+)/buy$", path)) and (d := self.head_dir(m[1])):
                return self.buy(m[1], d)
            name, what, d = self.route()
            if not d:
                return self.send(404, "Kopf nicht gefunden")
            try:
                data = json.loads(self.body() or b"{}")
            except ValueError:
                return self.send(400, "kein gültiges JSON")
            man_path = d / "manifest.json"
            man = json.loads(man_path.read_text(encoding="utf-8"))
            if what == "manifest":
                player = clean_player(data.get("player"))
                nxt = {k: v for k, v in (data.get("next_render") or {}).items() if k in RENDER_KEYS}
                if player:
                    man["player"] = player
                if nxt:
                    man["next_render"] = nxt
                if isinstance(data.get("alt"), str):
                    man["alt"] = data["alt"][:300]
                write_pages(d, man)
                return self.json(man)
            if what == "rename":
                return self.rename_head(name, d, man, data)
            if what == "video":
                return self.head_video(d, man, data)
            if what == "variant":
                made = self.make_variant(name, d, man, data)
                if not made:
                    return
                name, d, man_path, man = made
                what = "render"
            if what == "render":
                st = man.get("settings") or {}
                photo = Path(st.get("photo", ""))
                storage.ensure(photo)
                if not photo.is_file():
                    return self.send(409, f"Foto nicht gefunden: {photo.name}. Bitte das Foto mit «Neues Portrait» "
                                          f"nochmal hochladen, mit dem gleichen Namen.")
                preview = bool(data.get("preview"))
                job = name if name.endswith("-preview") or not preview else name + "-preview"
                args = ["--from", str(man_path)] + (["--preview"] if preview else [])
                device = self.device(data.get("device"))
                if device is False:
                    return
                if device is None:
                    return self.send(409, "GPU ist nicht eingerichtet (RUNPOD_API_KEY fehlt auf dem Server).")
                label = f"{name}: {'schnelle Probe' if preview else 'neu erstellen'}" + (" (neue Variante)" if data.get("_new") else "")
                self.jobs.add(job, args, self.work, script=SCRIPTS[device], device=device, page="editor", head=job, label=label)
                return self.json(self.jobs.legacy("editor"))
            self.send(405, "")

        def head_video(self, d: Path, man: dict, data: dict):
            """
            The video this portrait plays on a trigger (player: data-lp-video, video-on). {"series": name} takes the
            video of that series (made on the page «Video» from the same photo), {"series": ""} takes it away.
            The file is copied next to the export, so the share link and the ZIP have it.
            """
            series = str(data.get("series") or "")
            for f in d.glob(f"{d.name}-video.*"):
                f.unlink()
            man.pop("video", None)
            if series:
                v = self.driver.series / series / "video"
                try:
                    vs = json.loads((v / "settings.json").read_text())
                    src = v / vs["file"]
                except (OSError, ValueError, KeyError):
                    vs, src = {}, None
                photo = Path((man.get("settings") or {}).get("photo", "")).stem
                if not NAME.match(series) or not src or vs.get("photo") != photo or not storage.ensure(src) or not src.is_file():
                    return self.send(404, "Dieses Video gibt es für dieses Portrait nicht.")
                dst = d / f"{d.name}-video{src.suffix}"
                shutil.copy2(src, dst)
                man["video"] = {"file": dst.name, "series": series, "seconds": vs.get("out_seconds"),
                                "back": bool(vs.get("back")), "bytes": dst.stat().st_size}
            write_pages(d, man)
            storage.STORE.kick()
            return self.json(man)

        def head_info(self, d: Path) -> dict:
            try:
                m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                m = {}
            r = m.get("render") or {}
            return {"name": d.name, "variant_of": m.get("variant_of"), "at": r.get("at"), "where": r.get("where"),
                    "preview": d.name.endswith("-preview"), "alt": m.get("alt") or "",
                    "poster": m.get("poster"), "sprite": m.get("sprite"), "grid": m.get("grid")}

        def free_name(self, root: str) -> str:
            k = 2
            while (self.dist / f"{root}-v{k}").exists():
                k += 1
            return f"{root}-v{k}"

        def make_variant(self, name, d, man, data):
            """
            A copy of this head that is then rendered with new values: the old result stays as it is.
            Starts with the old images (shown until the new render is done), the mask and the tuned player values.
            Answers the request itself on an error and returns None.
            """
            root = man.get("variant_of") or re.sub(r"-v\d+$", "", name.removesuffix("-preview"))
            new = re.sub(r"[^a-z0-9-]+", "-", str(data.get("name") or "").lower()).strip("-")[:60] or self.free_name(root)
            if not NAME.match(new) or new.endswith("-preview"):
                return self.send(400, "Name: nur a–z, 0–9 und -, nicht auf -preview enden.")
            if (self.dist / new).exists():
                return self.send(409, f"«{new}» gibt es schon. Bitte einen anderen Namen.")
            if not BILLING.head_paid(self.account(), new, root) and (why := self.head_refused(new)):
                return self.send(402, why)
            nd = self.dist / new
            nd.mkdir(parents=True)
            for f in d.iterdir():
                if f.is_file() and not f.name.startswith(".") and f.name != "manifest.json":
                    shutil.copy2(f, nd / (f"{new}-mask.png" if f.name == man.get("mask") else f.name))
            m = dict(man, name=new, variant_of=root, created_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            if man.get("mask"):
                m["mask"] = f"{new}-mask.png"
            nxt = {k: v for k, v in (data.get("next_render") or {}).items() if k in RENDER_KEYS}
            if nxt:
                m["next_render"] = nxt
            player = clean_player(data.get("player"))
            if player:
                m["player"] = player
            write_pages(nd, m)
            data["_new"] = True
            return new, nd, nd / "manifest.json", m

        def busy(self, name) -> bool:
            return any(j["state"] in ("queued", "running") and j.get("head") in (name, name + "-preview")
                       for j in JOBS.list(None if self.admin else self.owner)["jobs"])

        def rename_head(self, name, d, man, data):
            new = re.sub(r"[^a-z0-9-]+", "-", str(data.get("to") or "").lower()).strip("-")[:60]
            if not NAME.match(new):
                return self.send(400, "Name: nur a–z, 0–9 und -.")
            if (self.dist / new).exists():
                return self.send(409, f"«{new}» gibt es schon.")
            if self.busy(name):
                return self.send(409, "Dieses Portrait wird gerade erstellt. Bitte warten.")
            tok = shares.token(d)
            d.rename(self.dist / new)
            ACCOUNTS.rename_paid(self.owner, name, new)
            nd = self.dist / new
            man["name"] = new
            if man.get("variant_of") == new:
                man.pop("variant_of")
            write_pages(nd, man)
            if tok:  # the public link keeps working
                shares.remove(d)
                with shares.lock:
                    s = shares._read()
                    s[tok] = {"dir": shares._rel(nd, shares.data), "created": int(time.time())}
                    shares._write(s)
            for o in self.dist.glob("*/manifest.json"):  # variants of the old name follow
                try:
                    om = json.loads(o.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if om.get("variant_of") == name:
                    om["variant_of"] = new
                    write_pages(o.parent, om)
            return self.json({"name": new})

        def delete_head(self, name, d):
            """Not really gone: moved to dist/.papierkorb/ (can be brought back by hand)."""
            if self.busy(name):
                return self.send(409, "Dieses Portrait wird gerade erstellt. Bitte warten.")
            if shares.token(d):
                shares.remove(d)
            trash = self.dist / ".papierkorb"
            trash.mkdir(exist_ok=True)
            gone = trash / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
            d.rename(gone)
            os.utime(gone)  # the 30 days of empty_trash_once() count from now
            return self.json({"deleted": name})

        def unused_name(self, root: str) -> str:
            """root, or root-2, root-3 …: a name no head, photo or running job of this account has."""
            root = root[:55]
            taken = {j.get("head") for j in JOBS.list(None if self.admin else self.owner)["jobs"] if j["state"] in ("queued", "running")}
            name, k = root, 2
            while (self.dist / name).exists() or name in taken or (self.fotos.is_dir() and any(self.fotos.glob(name + ".*"))):
                name, k = f"{root}-{k}", k + 1
            return name

        def head_refused(self, name):
            """Free trial: why this account may not make one more head (None = ok; the admin always may)."""
            if self.admin:
                return None
            return BILLING.new_head_refused(self.me, self.dist, name.removesuffix("-preview"),
                                            {j.get("head") for j in self.jobs.active()}, currency=self.currency())

        def new_head(self):
            """A new photo: body = the image, query = name, alt, full=1, preview=1."""
            q = parse_qs(urlparse(self.path).query)
            name = re.sub(r"[^a-z0-9-]+", "-", (q.get("name", [""])[0]).lower()).strip("-")[:60]
            auto = q.get("auto", ["0"])[0] == "1"  # light editor: the name comes from the file, never replaces a head
            if auto:
                name = self.unused_name(name.removesuffix("-preview") or "portrait")
            if not NAME.match(name):
                return self.send(400, "Name fehlt: nur Buchstaben, Zahlen und - erlaubt.")
            if why := self.head_refused(name) or self.jobs.refused():  # free trial
                return self.send(402, why)
            try:
                img = self.body()
            except ValueError:
                return self.send(413, "Foto zu gross (max. 60 MB).")
            ext = next((e for sig, e in PHOTO_TYPES.items() if img.startswith(sig)), None)
            if not ext or (ext == ".webp" and img[8:12] != b"WEBP"):
                return self.send(400, "Bitte ein JPG, PNG oder WebP hochladen.")
            fotos = self.fotos
            fotos.mkdir(parents=True, exist_ok=True)
            for old in fotos.glob(name + ".*"):
                old.unlink()
            photo = fotos / (name + ext)
            photo.write_bytes(img)
            args = [str(photo), "--name", name, "--out", str(self.dist), "--alt", q.get("alt", [""])[0][:300]]
            if q.get("full", ["1"])[0] == "1":
                args.append("--full")
            if q.get("preview", ["0"])[0] == "1":
                args.append("--preview")
            # a new portrait gets the three more faces at once (expressions=none in the query: without them; or other names):
            # making them later costs one more job. A quick test makes none, but the full render after it does.
            args += ["--expressions", q.get("expressions", ["alle"])[0][:80]]
            job = name + ("-preview" if "--preview" in args else "")
            device = self.device(q.get("device", ["auto"])[0])
            if device is False:
                return
            if device is None:
                return self.send(409, "GPU ist nicht eingerichtet (RUNPOD_API_KEY fehlt auf dem Server).")
            label = f"{name}: neues Portrait" + (" (schnelle Probe)" if "--preview" in args else "")
            self.jobs.add(job, args, self.work, script=SCRIPTS[device], device=device, page="editor", head=job, label=label)
            return self.json({**self.jobs.legacy("editor"), "head": job, "device": device})

        # ---- accounts
        def login_email(self):
            form = self.form()
            email = form.get("email", "").strip().lower()[:200]
            back = "/start" if form.get("from") == "start" else "/login"
            if form.get("website"):  # a hidden field only robots fill in: say ok, send nothing
                return self.page(200, '<p class="ok">Die E-Mail ist unterwegs.</p>')
            if not (ACCOUNTS.allow_try("ip:" + self.ip(), 10) and ACCOUNTS.allow_try("mail:" + email, 3)):
                return self.page(429, '<p class="err">Zu viele Versuche. Bitte 10 Minuten warten.</p>')
            if not ACCOUNTS.mail.on:
                return self.page(200, "<p>Der E-Mail-Versand ist noch nicht eingerichtet. Bitte Ben um einen Link zum "
                                      'Anmelden.</p><p><a href="/login">Zurück</a></p>')
            try:
                if not signup_on():
                    ACCOUNTS.send_link(email, self.base_url(), self.lang())
                elif ACCOUNTS.by_email(email) or ACCOUNTS.allow_try("signup:all", SIGNUP_MAX_DAY, 86400):
                    ACCOUNTS.send_start(email, self.base_url(), self.lang())
                else:
                    return self.page(429, '<p class="err">Heute haben sich sehr viele Leute angemeldet. Bitte versuch es '
                                          'morgen wieder, oder schreib uns: hello@lookingportrait.com</p>')
            except Exception as e:  # noqa: BLE001
                print("Mail-Fehler:", e, flush=True)
                return self.page(502, '<p class="err">Die E-Mail konnte nicht gesendet werden. Bitte später nochmals '
                                      'versuchen.</p><p><a href="/login">Zurück</a></p>')
            # the same answer for every address: nobody can test which emails have an account
            if signup_on():
                return self.page(200, f'<p class="ok">Die E-Mail an <b>{esc(email)}</b> ist unterwegs. Öffne sie und klick auf '
                                      f'den Link. Er gilt 30 Minuten.</p><p>Nichts bekommen? Schau im Spam-Ordner nach.</p>'
                                      f'<p><a href="{back}">Zurück</a></p>')
            return self.page(200, f'<p class="ok">Wenn <b>{esc(email)}</b> ein Konto hat, kommt gleich eine E-Mail mit '
                                  f'dem Link. Er gilt 30 Minuten.</p><p>Nichts bekommen? Schau im Spam-Ordner nach.</p>'
                                  f'<p><a href="/login">Zurück</a></p>')

        def all_users(self):
            return [ACCOUNTS.user(k) for k in ACCOUNTS.db["users"]]

        def accounts_list(self):
            from lookingportrait.accounts import month_start
            month, total = ACCOUNTS.usage(month_start()), ACCOUNTS.usage()
            users = []
            for u in sorted(self.all_users(), key=lambda u: u["created"]):
                sp = ACCOUNTS.space(u["id"]) / "dist"
                heads = sorted(p.parent.name for p in sp.glob("*/manifest.json")) if u["role"] != "admin" else []
                users.append({**{k: u.get(k) for k in ("id", "email", "name", "role", "active", "gpu", "gpu_limit_usd", "pro", "lang",
                                                         "plan", "paid", "credits", "created", "last_login")},
                              "heads": heads, "month": month.get(u["id"], {}), "total": total.get(u["id"], {})})
            self.json({"users": users, "mail": ACCOUNTS.mail.on, "admin_month": month.get(ADMIN, {}),
                       "admin_total": total.get(ADMIN, {}), "viewing": self.viewing["id"] if self.viewing else None})

        def accounts_post(self, path):
            try:
                data = json.loads(self.body() or b"{}")
            except ValueError:
                return self.send(400, "kein gültiges JSON")
            if path == "/api/view":  # work in a friend's folder, or back to your own (id null)
                uid = data.get("id")
                u = ACCOUNTS.user(uid) if isinstance(uid, str) and re.match(r"^[0-9a-f]{12}$", uid) else None
                c = f"lp_as={u['id']}; Path=/; Max-Age=43200; HttpOnly; SameSite=Lax" if u else "lp_as=; Path=/; Max-Age=0"
                body = json.dumps({"viewing": u["id"] if u else None}).encode()
                self.send_response(200)
                for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                             ("Cache-Control", "no-store"), ("Set-Cookie", c)):
                    self.send_header(k, v)
                self.end_headers()
                return self.wfile.write(body)
            try:
                if path == "/api/accounts":  # invite
                    u = ACCOUNTS.create(data.get("email", ""), data.get("name", ""), data.get("role", "user"),
                                        by=self.me["id"], gpu=data.get("gpu", True),
                                        gpu_limit_usd=data.get("gpu_limit_usd", 3), lang=data.get("lang", "en"))
                    stats.log("signup", u["id"], kind="invite")
                    return self.invite(u, data.get("send", True))
                m = re.match(r"^/api/accounts/([0-9a-f]{12})(/link)?$", path)
                if not m:
                    return self.send(404, "")
                u = ACCOUNTS.user(m[1])
                if not u:
                    return self.send(404, "Konto nicht gefunden")
                if m[2]:  # a new login link (7 days), e.g. when the mail did not arrive
                    return self.invite(u, data.get("send", False))
                ACCOUNTS.update(m[1], data)
                return self.accounts_list()
            except ValueError as e:
                return self.send(400, str(e))

        def invite(self, u, send):
            link = f"{self.base_url()}/login/link?t={ACCOUNTS.link_token(u['id'], 'invite')}"
            sent, err = False, ""
            if send and ACCOUNTS.mail.on:
                try:
                    ACCOUNTS.send_invite(u, link)
                    sent = True
                except Exception as e:  # noqa: BLE001
                    err = f"E-Mail ging nicht raus: {e}"
            return self.json({"id": u["id"], "email": u["email"], "link": link, "sent": sent, "error": err})

        # ---- support chat (lookingportrait/support.py)
        def support_mine(self) -> dict:
            """The conversation of the logged-in customer."""
            uid = self.me["id"]
            return {"admin": False, "messages": support.messages(uid), "unread": support.unread(uid, "user"),
                    "mail": ACCOUNTS.mail.on and bool(self.me["email"])}

        def support_thread(self, u: dict) -> dict:
            """For the admin: one conversation, with the account and its portraits."""
            dist = ACCOUNTS.space(u["id"]) / "dist"
            heads = [self.head_info(p.parent) for p in sorted(dist.glob("*/manifest.json")) if NAME.match(p.parent.name)]
            return {"user": {k: u.get(k) for k in ("id", "email", "name", "plan", "paid", "active", "created", "last_login")},
                    "heads": heads, "messages": support.messages(u["id"]), "unread": support.unread(u["id"], "admin")}

        def support_user(self, uid: str) -> dict | None:
            u = ACCOUNTS.user(uid)
            return u if u and u["role"] != "admin" else None

        def support_get(self, path):
            if path == "/api/support":
                if self.admin:
                    return self.json({"admin": True, "unread": support.unread_admin(), "threads": support.overview(),
                                      "mail": ACCOUNTS.mail.on})
                return self.json(self.support_mine())
            if not self.admin:
                return self.send(403, "nur für den Admin")
            m = re.match(r"^/api/support/([0-9a-f]{12})(?:/pic/([^/]+))?$", path)
            u = self.support_user(m[1]) if m else None
            if not u:
                return self.send(404, "Konto nicht gefunden")
            if not m[2]:
                return self.json(self.support_thread(u))
            # the picture of one portrait of this customer (the admin's own /dist/ shows other files)
            d = ACCOUNTS.space(u["id"]) / "dist" / m[2]
            if not NAME.match(m[2]) or not (d / "manifest.json").is_file():
                return self.send(404, "nicht gefunden")
            storage.ensure(d)
            return self.send(200, share.preview_image(d, json.loads((d / "manifest.json").read_text(encoding="utf-8"))), "image/jpeg")

        def support_post(self, path):
            try:
                data = json.loads(self.body() or b"{}")
            except ValueError:
                return self.send(400, "kein gültiges JSON")
            try:
                if not self.admin:
                    uid = self.me["id"]
                    if path == "/api/support/seen":
                        support.seen(uid, "user")
                    elif path == "/api/support":
                        if not ACCOUNTS.allow_try("support:" + uid, 20):
                            return self.send(429, "Das waren viele Nachrichten. Bitte warte ein paar Minuten.")
                        head = str(data.get("head") or "")
                        support.post(uid, "user", data.get("text"), head if self.head_dir(head) else None, self.base_url())
                    else:
                        return self.send(404, "")
                    return self.json(self.support_mine())
                m = re.match(r"^/api/support/([0-9a-f]{12})(/seen)?$", path)
                u = self.support_user(m[1]) if m else None
                if not u:
                    return self.send(404, "Konto nicht gefunden")
                if m[2]:
                    support.seen(u["id"], "admin")
                else:
                    support.post(u["id"], "admin", data.get("text"), None, self.base_url())
                return self.json(self.support_thread(u))
            except ValueError as e:
                return self.send(400, str(e))

        def device(self, want):
            """cpu or gpu; None = gpu asked but not set up (answered already when the account may not use it)."""
            if want in (None, "", "auto"):  # the standard: the GPU when this account may use it, else the server
                return "gpu" if gpu.available() and not self.jobs.gpu_refused() else "cpu"
            if want != "gpu":
                return "cpu"
            if why := self.jobs.gpu_refused():
                self.send(402, why)
                return False
            return "gpu" if gpu.available() else None

        def do_PUT(self):
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
            if not self.allowed():
                return
            if urlparse(self.path).path == "/api/driver/mask":
                return self.driver.mask(self, "PUT")
            name, what, d = self.route()
            if not d or what != "mask":
                return self.send(404, "")
            png = self.body()
            if not png.startswith(b"\x89PNG"):
                return self.send(400, "Maske muss PNG sein")
            mask = f"{name}-mask.png"
            (d / mask).write_bytes(png)
            man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            man["mask"] = mask
            write_pages(d, man)
            self.json(man)

        def do_DELETE(self):
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
            if not self.allowed():
                return
            if m := re.match(r"^/api/accounts/([0-9a-f]{12})$", urlparse(self.path).path):
                if not self.admin:
                    return self.send(403, "nur für den Admin")
                try:
                    ACCOUNTS.delete(m[1])
                except KeyError:
                    return self.send(404, "Konto nicht gefunden")
                support.drop(m[1])
                stats.log("deleted", m[1])
                return self.accounts_list()
            if urlparse(self.path).path == "/api/driver/mask":
                return self.driver.mask(self, "DELETE")
            if self.api3d.delete(self, unquote(urlparse(self.path).path)):
                return
            if (m := re.match(r"^/api/heads/([^/]+)/share$", urlparse(self.path).path)) and (d := self.head_dir(m[1])):
                return self.json({"removed": shares.remove(d)})
            if (m := re.match(r"^/api/heads/([^/]+)$", unquote(urlparse(self.path).path))) and (d := self.head_dir(m[1])):
                return self.delete_head(m[1], d)
            name, what, d = self.route()
            if not d or what != "mask":
                return self.send(404, "")
            man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            if man.pop("mask", None):
                (d / f"{name}-mask.png").unlink(missing_ok=True)
            write_pages(d, man)
            self.json(man)

    return H


TRASH_DAYS = 30  # the privacy page (site/datenschutz.html) promises this


def empty_trash_once(data: Path, now: float | None = None) -> int:
    """Removes deleted heads (dist/.papierkorb/ of the admin and of every account) that are older than TRASH_DAYS."""
    now, n = now or time.time(), 0
    for trash in [data / "dist" / ".papierkorb", *data.glob("users/*/dist/.papierkorb")]:
        for d in trash.iterdir() if trash.is_dir() else []:
            try:
                if now - d.stat().st_mtime > TRASH_DAYS * 86400:
                    shutil.rmtree(d) if d.is_dir() else d.unlink()
                    n += 1
            except OSError as e:
                print("Papierkorb:", e, flush=True)
    return n


def empty_trash(data: Path):
    while True:
        empty_trash_once(data)
        time.sleep(12 * 3600)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", type=Path, default=Path(os.environ.get("LP_DATA", ROOT)),
                   help="folder with dist/, work/ and fotos/ (default: the project folder)")
    p.add_argument("--host", default="127.0.0.1", help="0.0.0.0 = reachable from other computers (needs a password)")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    data = a.data.resolve()
    (data / "dist").mkdir(parents=True, exist_ok=True)
    password = os.environ.get("EDITOR_PASSWORD") or None
    if a.host not in ("127.0.0.1", "localhost") and not password:
        sys.exit("Für --host " + a.host + " braucht es ein Passwort: EDITOR_PASSWORD=… setzen.")
    if password and len(password) < 10:
        sys.exit("EDITOR_PASSWORD ist zu kurz (mindestens 10 Zeichen).")
    auth = Auth(password, data / ".editor-secret")
    global JOBS, POOL, ACCOUNTS, BILLING, PUBLIC_URL, GEO
    GEO = True
    ACCOUNTS = Accounts(data, auth.secret)
    BILLING = Billing(data, ACCOUNTS)  # free trial and payment
    local = a.host in ("127.0.0.1", "localhost")
    PUBLIC_URL = (os.environ.get("PUBLIC_URL") or ("" if local else "https://editor.lookingportrait.com")).rstrip("/")
    POOL = gpu.Pool(data / ".gpu-pods.json")
    store = storage.init(data)  # customer files in an S3 bucket, when S3_* is set (lookingportrait/storage.py)

    def job_end(t, secs, usd):
        store.kick()  # new files: copy them to the bucket soon
        ACCOUNTS.record(t.owner, t.label, t.device, secs, usd, page=t.page, head=t.head, state=t.state, retry=t.retry)
        if t.owner != ADMIN and t.page == "editor" and t.state == "done" and t.head:
            try:
                ACCOUNTS.send_ready(t.owner, t.head, PUBLIC_URL)
            except Exception as e:  # noqa: BLE001
                print("Mail-Fehler:", e, flush=True)

    JOBS = Jobs(POOL, data / ".render-jobs.json", on_end=job_end, before_run=lambda t: store.ensure_args(t.args))
    Settings.path = data / ".editor-settings.json"
    Settings.apply(Settings.load())
    if gpu.available():
        POOL.start()  # deletes GPUs a crashed or updated server left running
        threading.Thread(target=gpu.sweep, kwargs={"max_age_s": 7200}, daemon=True).start()  # and older strays
    JOBS.resume(old_note=data / ".render-job.json")
    threading.Thread(target=empty_trash, args=(data,), daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(data, auth))
    url = f"http://localhost:{a.port}/"
    print(f"Editor: {url}  Daten: {data}  Passwort: {'ja' if auth.on else 'nein'}  E-Mail: {'ja' if ACCOUNTS.mail.on else 'nein'}  Selbst anmelden: {'ja' if signup_on() else 'nein'}  Bezahlen: {'ja' if BILLING.on else 'nein'}  S3: {'ja' if store.on else 'nein'}   (Ctrl+C zum Beenden)", flush=True)
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
