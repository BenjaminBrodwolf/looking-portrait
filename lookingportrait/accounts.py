"""Accounts for the online editor (edit.py): friends log in with a link by email, no password.

- The admin (Ben) logs in with the old shared password (EDITOR_PASSWORD) or with an email account that has role "admin".
  The admin works in the data folder itself (dist/, fotos/, driver/ ...), as before.
- Every other account works in its own folder data/users/<id>/ (same layout). So each person sees only their own heads.
- The admin invites people (accounts page). An invite is a link (valid 7 days). If SMTP is set up, the link is also sent
  by email; else the admin copies it and sends it himself (e.g. WhatsApp).
- Login later: type the email on /login, get a new link by email (valid 30 min). Links work once.
- Self sign-up (SIGNUP, on by default when email works): anybody types an email on /start, gets a link, and the first
  click makes a "trial" account (lookingportrait/billing.py holds its limits and the payment).
- Usage (CPU time, GPU time and cost) is written per account to data/.usage.jsonl. Each account has a GPU switch and a
  GPU limit in USD per month. Later a subscription (e.g. Stripe) only has to set "plan", "gpu" and "gpu_limit_usd".

Files under --data:
  .accounts.json   {"users": {id: {...}}, "tokens": {sha256(token): {"uid", "exp", "kind"}}}
  .usage.jsonl     one line per finished job: {"t", "uid", "label", "device", "seconds", "usd", "page", "head", "state"}
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import threading
import time
import html
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", re.I)
ADMIN = "admin"  # the id of the password login
INVITE_DAYS = 7
LINK_MIN = 30
DEFAULT_GPU_LIMIT = 3.0  # USD per month for a new account
TRIAL_GPU_LIMIT = float(os.environ.get("TRIAL_GPU_USD") or 1.0)  # USD per month for an account that signed up itself
HEAD = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")


def now():
    return time.time()


def month_start(t=None) -> float:
    lt = time.localtime(t or now())
    return time.mktime((lt.tm_year, lt.tm_mon, 1, 0, 0, 0, 0, 0, -1))


def lang_of(v) -> str:
    """The language of an account or a mail: "en" or "de". Accounts from before 2026-12-10 have none: they are German."""
    return "en" if v == "en" else "de"


def mail_html(subject: str, text: str, button: str, lang: str = "de") -> str:
    """The HTML form of a mail, in the look of lookingportrait.com (paper, serif title, tomato button).
    Tables and inline styles only: that is what mail programs show the same way."""
    font = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
    serif = "Georgia,'Times New Roman',serif"
    eye = ('<span style="display:inline-block;width:20px;height:20px;border:2px solid #17131c;border-radius:50%;background:#ffffff;'
           'text-align:center;line-height:20px;font-size:12px;color:#17131c;vertical-align:middle">&#9679;</span>')
    en = lang == "en"
    no_button = ("Does the button not work? Copy this link into your browser:" if en
                 else "Geht der Knopf nicht? Kopiere diesen Link in deinen Browser:")
    claim = "Portraits that look back" if en else "Porträts, die zurückschauen"
    site = "https://lookingportrait.com" if en else "https://lookingportrait.com/de/"
    parts = []
    blocks = [b.strip() for b in text.strip().split("\n\n") if b.strip()]
    if blocks and blocks[-1] == "Looking Portrait":
        blocks.pop()  # the signature: the footer has it
    for b in blocks:
        if b.startswith(("http://", "https://")) and " " not in b and "\n" not in b:
            url = html.escape(b, quote=True)
            parts.append(f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:26px 0"><tr>'
                         f'<td style="background:#ff4f2e;border:2px solid #17131c;border-radius:999px">'
                         f'<a href="{url}" style="display:inline-block;padding:13px 30px;font:700 16px {font};color:#ffffff;'
                         f'text-decoration:none">{html.escape(button)}</a></td></tr></table>'
                         f'<p style="margin:0 0 18px;font:13px/1.5 {font};color:#5e5566">{no_button}<br><a href="{url}" style="color:#5e5566;word-break:break-all">{url}</a></p>')
        else:
            parts.append(f'<p style="margin:0 0 16px;font:16px/1.55 {font};color:#17131c">{html.escape(b).replace(chr(10), "<br>")}</p>')
    return f"""<!doctype html>
<html lang="{lang_of(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light"><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#f5efe3">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f5efe3"><tr><td align="center" style="padding:32px 14px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
<tr><td style="padding:0 6px 18px;font:700 21px {serif};color:#17131c">{eye}{eye}&nbsp; Looking Portrait</td></tr>
<tr><td style="background:#fffdf8;border:2px solid #17131c;border-radius:18px;padding:30px 30px 14px">
<h1 style="margin:0 0 18px;font:700 27px/1.15 {serif};color:#17131c;letter-spacing:-.01em">{html.escape(subject)}</h1>
{"".join(parts)}
</td></tr>
<tr><td style="padding:18px 6px 0;font:13px/1.6 {font};color:#5e5566">Looking Portrait · {claim}<br>
<a href="{site}" style="color:#5e5566">lookingportrait.com</a> ·
<a href="mailto:hello@lookingportrait.com" style="color:#5e5566">hello@lookingportrait.com</a></td></tr>
</table></td></tr></table></body></html>
"""


class Mail:
    """Sends email over SMTP. Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD (and SMTP_PORT, MAIL_FROM if needed)."""

    def __init__(self, env=os.environ):
        self.host = env.get("SMTP_HOST") or ""
        self.port = int(env.get("SMTP_PORT") or 465)
        self.user = env.get("SMTP_USER") or ""
        self.password = env.get("SMTP_PASSWORD") or ""
        self.sender = env.get("MAIL_FROM") or self.user
        self.sent: list[EmailMessage] = []  # for tests (SMTP_HOST=test)

    @property
    def on(self) -> bool:
        return bool(self.host and self.sender and (self.password or self.host == "test"))

    def send(self, to: str, subject: str, text: str, button: str = "Öffnen", lang: str = "de", reply_to: str = ""):
        """text = the plain mail. The same text also goes out as HTML in the look of the web site:
        a line that is only a link becomes a button with the label `button`."""
        msg = EmailMessage()
        msg["From"] = f"Looking Portrait <{self.sender}>"
        msg["To"] = to
        msg["Subject"] = subject
        # complete headers: mail without Date / Message-ID looks like spam to many filters
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=self.sender.rpartition("@")[2] or "lookingportrait.com")
        msg["Reply-To"] = reply_to or self.sender  # support chat: an answer by email goes to the customer
        msg["Auto-Submitted"] = "auto-generated"
        msg.set_content(text)
        msg.add_alternative(mail_html(subject, text, button, lang), subtype="html")
        msg["Content-Language"] = lang_of(lang)
        if self.host == "test":
            self.sent.append(msg)
            return
        ctx = ssl.create_default_context()
        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, context=ctx, timeout=20) as s:
                s.login(self.user, self.password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=20) as s:
                s.starttls(context=ctx)
                s.login(self.user, self.password)
                s.send_message(msg)


class Accounts:
    def __init__(self, data: Path, secret: bytes, mail: Mail | None = None):
        self.data = data
        self.path = data / ".accounts.json"
        self.usage_path = data / ".usage.jsonl"
        self.key = hashlib.sha256(secret + b"accounts").digest()
        self.mail = mail or Mail()
        self.lock = threading.RLock()
        self.tries: dict[str, list[float]] = {}
        self.db = self._load()

    # ---- storage
    def _load(self) -> dict:
        try:
            db = json.loads(self.path.read_text())
        except (OSError, ValueError):
            db = {}
        db.setdefault("users", {})
        db.setdefault("tokens", {})
        return db

    def _save(self):
        t = now()
        self.db["tokens"] = {k: v for k, v in self.db["tokens"].items() if v["exp"] > t}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.db, indent=1))
        os.replace(tmp, self.path)

    # ---- users
    def user(self, uid: str) -> dict | None:
        if uid == ADMIN:
            return {"id": ADMIN, "email": "", "name": "Admin (Passwort)", "role": "admin", "active": True, "gpu": True,
                    "gpu_limit_usd": 0, "plan": "owner"}
        u = self.db["users"].get(uid)
        return {"id": uid, **u} if u else None

    def by_email(self, email: str) -> dict | None:
        email = (email or "").strip().lower()
        return next((self.user(k) for k, u in self.db["users"].items() if u["email"] == email), None)

    def create(self, email: str, name: str = "", role: str = "user", by: str = ADMIN, gpu: bool = True,
               gpu_limit_usd: float = DEFAULT_GPU_LIMIT, plan: str = "friend", lang: str = "en") -> dict:
        email = (email or "").strip().lower()
        if not EMAIL.match(email):
            raise ValueError("Bitte eine gültige E-Mail-Adresse eingeben.")
        with self.lock:
            if self.by_email(email):
                raise ValueError("Diese E-Mail hat schon ein Konto.")
            uid = secrets.token_hex(6)
            self.db["users"][uid] = {"email": email, "name": (name or "").strip()[:80], "role": "admin" if role == "admin" else "user",
                                     "active": True, "gpu": bool(gpu), "gpu_limit_usd": self._limit(gpu_limit_usd),
                                     "plan": plan, "paid": [], "created": now(), "invited_by": by, "last_login": None, "gen": 1,
                                     "lang": "de" if lang == "de" else "en"}
            self._save()
            return self.user(uid)

    @staticmethod
    def _limit(v) -> float:
        return round(max(0.0, min(1000.0, float(v))), 2)

    def update(self, uid: str, data: dict) -> dict:
        with self.lock:
            u = self.db["users"].get(uid)
            if not u:
                raise KeyError(uid)
            if "name" in data:
                u["name"] = str(data["name"]).strip()[:80]
            if data.get("role") in ("admin", "user"):
                u["role"] = data["role"]
            if "active" in data:
                u["active"] = bool(data["active"])
                if not u["active"]:
                    u["gen"] += 1  # logs the person out
            if "gpu" in data:
                u["gpu"] = bool(data["gpu"])
            if "gpu_limit_usd" in data:
                u["gpu_limit_usd"] = self._limit(data["gpu_limit_usd"])
            if data.get("lang") in ("de", "en"):  # language of the mails (the page sets it: cookie lp_lang)
                u["lang"] = data["lang"]
            if data.get("currency") in ("CHF", "EUR", "USD"):  # what the person pays in (lookingportrait/billing.py)
                u["currency"] = data["currency"]
            if "pro" in data:  # «Profi-Modus»: may open the full editor, not only the light one
                u["pro"] = bool(data["pro"])
            if data.get("plan") and re.match(r"^[a-z0-9_-]{1,30}$", str(data["plan"])):
                u["plan"] = data["plan"]
            if isinstance(data.get("paid"), list):  # heads that are unlocked (bought, or a gift from the admin)
                u["paid"] = sorted({str(h) for h in data["paid"] if HEAD.match(str(h))})[:500]
            if "credits" in data:  # team pack: portraits this account may still unlock without a payment
                try:
                    u["credits"] = max(0, min(500, int(data["credits"])))
                except (TypeError, ValueError):
                    pass
            if data.get("logout"):
                u["gen"] += 1
            self._save()
            return self.user(uid)

    def delete(self, uid: str):
        """Removes the account and its open links. Its files stay in data/users/<id>/."""
        with self.lock:
            if self.db["users"].pop(uid, None) is None:
                raise KeyError(uid)
            self.db["tokens"] = {k: v for k, v in self.db["tokens"].items() if v["uid"] != uid}
            self._save()

    # ---- unlocked heads (lookingportrait/billing.py)
    def add_paid(self, uid: str, head: str, gpu_plus: float = 0.0) -> bool:
        """Marks a head as unlocked. True when it was not unlocked before."""
        with self.lock:
            u = self.db["users"].get(uid)
            if not u or head in u.setdefault("paid", []):
                return False
            u["paid"].append(head)
            if gpu_plus and u.get("gpu_limit_usd"):  # 0 = no limit: stays
                u["gpu_limit_usd"] = self._limit(u["gpu_limit_usd"] + gpu_plus)
            self._save()
            return True

    def add_credits(self, uid: str, n: int) -> int:
        """Team pack: n more portraits this account may unlock without a payment. Returns how many it has now."""
        with self.lock:
            u = self.db["users"].get(uid)
            if not u:
                return 0
            u["credits"] = max(0, int(u.get("credits") or 0) + int(n))
            self._save()
            return u["credits"]

    def take_credit(self, uid: str) -> bool:
        """Uses one portrait of the team pack. False when none is left."""
        with self.lock:
            u = self.db["users"].get(uid)
            if not u or int(u.get("credits") or 0) < 1:
                return False
            u["credits"] = int(u["credits"]) - 1
            self._save()
            return True

    def rename_paid(self, uid: str, old: str, new: str):
        with self.lock:
            u = self.db["users"].get(uid)
            if u and old in u.get("paid", []):
                u["paid"] = [new if h == old else h for h in u["paid"]]
                self._save()

    def space(self, uid: str) -> Path:
        """The data folder of an account. Admins work in the data folder itself."""
        u = self.user(uid)
        if not u or u["role"] == "admin":
            return self.data
        return self.data / "users" / uid

    # ---- links
    def link_token(self, uid: str, kind: str = "login") -> str:
        tok = secrets.token_urlsafe(32)
        exp = now() + (INVITE_DAYS * 86400 if kind == "invite" else LINK_MIN * 60)
        with self.lock:
            self.db["tokens"][hashlib.sha256(tok.encode()).hexdigest()] = {"uid": uid, "exp": exp, "kind": kind}
            self._save()
        return tok

    def signup_token(self, email: str, lang: str = "en") -> str:
        """A link for an email that has no account yet. The account is made when the link is used."""
        tok = secrets.token_urlsafe(32)
        with self.lock:
            self.db["tokens"][hashlib.sha256(tok.encode()).hexdigest()] = {"uid": "", "email": email, "kind": "signup",
                                                                           "exp": now() + LINK_MIN * 60, "lang": "de" if lang == "de" else "en"}
            self._save()
        return tok

    def peek(self, tok: str) -> dict | None:
        t = self.db["tokens"].get(hashlib.sha256((tok or "").encode()).hexdigest())
        if not t or t["exp"] < now():
            return None
        if t.get("kind") == "signup":
            return self.by_email(t["email"]) or {"id": "", "email": t["email"], "name": "", "active": True, "new": True}
        u = self.user(t["uid"])
        return u if u and u["active"] else None

    def use(self, tok: str) -> dict | None:
        """A link was clicked: the account, once. None if the link is unknown, used, old, or the account is locked."""
        with self.lock:
            h = hashlib.sha256((tok or "").encode()).hexdigest()
            t = self.db["tokens"].pop(h, None)
            if not t or t["exp"] < now():
                self._save()
                return None
            if t.get("kind") == "signup":  # first click: the account is made now (the email is proven)
                old = self.by_email(t["email"])
                t["uid"] = old["id"] if old else self.create(t["email"], by="signup", gpu_limit_usd=TRIAL_GPU_LIMIT,
                                                             plan="trial", lang=t.get("lang", "de"))["id"]
            u = self.db["users"].get(t["uid"])
            if not u or not u["active"]:
                self._save()
                return None
            u["last_login"] = now()
            self._save()
            return self.user(t["uid"])

    def allow_try(self, key: str, limit: int, window: int = 600) -> bool:
        t = now()
        recent = [x for x in self.tries.get(key, []) if t - x < window]
        if len(recent) >= limit:
            self.tries[key] = recent
            return False
        self.tries[key] = recent + [t]
        return True

    def send_link(self, email: str, base_url: str, lang: str | None = None) -> bool:
        """Login by email. True when a mail went out (only for known, active accounts).
        lang = the language of the page the person is on; without it, the language of the account."""
        u = self.by_email(email)
        if not u or not u["active"] or not self.mail.on:
            return False
        tok = self.link_token(u["id"], "login")
        lang = lang_of(lang or u.get("lang"))
        hello = (" " + u["name"]) if u["name"] else ""
        link = f"{base_url}/login/link?t={tok}"
        if lang == "en":
            self.mail.send(u["email"], "Your login for Looking Portrait",
                           f"Hello{hello}\n\n"
                           f"With this link you log in to the portrait editor:\n\n{link}\n\n"
                           f"The link is valid for {LINK_MIN} minutes and only once.\n\n"
                           f"You did not ask for this? Then you can simply delete this email.\n\n"
                           f"Looking Portrait\n", button="Log in", lang=lang)
            return True
        self.mail.send(u["email"], "Dein Login für Looking Portrait",
                       f"Hallo{hello}\n\n"
                       f"Mit diesem Link meldest du dich im Portrait-Editor an:\n\n{link}\n\n"
                       f"Der Link gilt {LINK_MIN} Minuten und nur einmal.\n\n"
                       f"Hast du das nicht angefordert? Dann kannst du diese E-Mail einfach löschen.\n\n"
                       f"Looking Portrait\n", button="Anmelden")
        return True

    def send_start(self, email: str, base_url: str, lang: str | None = None) -> str:
        """Login or sign-up by email: a known address gets a login link, a new one a link that makes a trial account.
        Returns "login", "signup" or "" (nothing sent: bad address, locked account)."""
        email = (email or "").strip().lower()
        if not self.mail.on or not EMAIL.match(email):
            return ""
        u = self.by_email(email)
        if u:
            return "login" if self.send_link(email, base_url, lang) else ""
        lang = "de" if lang == "de" else "en"  # English is the default
        tok = self.signup_token(email, lang)
        link = f"{base_url}/login/link?t={tok}"
        if lang == "en":
            self.mail.send(email, "Welcome to Looking Portrait",
                           f"Hello\n\nGreat that you are trying Looking Portrait. You can try 3 portraits for free. "
                           f"This link takes you into the editor:\n\n"
                           f"{link}\n\n"
                           f"The link is valid for {LINK_MIN} minutes and only once. Later you log in with your email address "
                           f"and get a new link each time. You do not need a password.\n\n"
                           f"You did not ask for this? Then you can simply delete this email. No account is created.\n\n"
                           f"Looking Portrait\n", button="Start now", lang=lang)
            return "signup"
        self.mail.send(email, "Willkommen bei Looking Portrait",
                       f"Hallo\n\nSchön, dass du Looking Portrait testest. Du kannst 3 Portraits gratis testen. "
                       f"Mit diesem Link kommst du in den Editor:\n\n"
                       f"{link}\n\n"
                       f"Der Link gilt {LINK_MIN} Minuten und nur einmal. Später meldest du dich mit deiner E-Mail-Adresse an "
                       f"und bekommst jedes Mal einen neuen Link. Ein Passwort brauchst du nicht.\n\n"
                       f"Hast du das nicht angefordert? Dann kannst du diese E-Mail einfach löschen. Es wird kein Konto erstellt.\n\n"
                       f"Looking Portrait\n", button="Jetzt starten")
        return "signup"

    def send_ready(self, uid: str, head: str, base_url: str) -> bool:
        """«Dein Portrait ist fertig»: to the account that started the render, in its language. False = nothing sent."""
        u = self.user(uid)
        if not u or not u["active"] or not u["email"] or not self.mail.on or not base_url:
            return False
        hello = (" " + u["name"]) if u["name"] else ""
        link = f"{base_url}/web/einfach.html?head={head}"
        if lang_of(u.get("lang")) == "en":
            self.mail.send(u["email"], "Your portrait is ready",
                           f"Hello{hello}\n\n"
                           f"Your portrait «{head}» is ready. Here you can view and adjust it:\n\n"
                           f"{link}\n\n"
                           f"Are you no longer logged in? Then enter your email address there. You get a new link.\n\n"
                           f"Looking Portrait\n", button="View portrait", lang="en")
            return True
        self.mail.send(u["email"], "Dein Portrait ist fertig",
                       f"Hallo{hello}\n\n"
                       f"Dein Portrait «{head}» ist fertig. Hier kannst du es ansehen und anpassen:\n\n"
                       f"{link}\n\n"
                       f"Bist du nicht mehr angemeldet? Dann gib dort deine E-Mail-Adresse ein. Du bekommst einen neuen Link.\n\n"
                       f"Looking Portrait\n", button="Portrait ansehen")
        return True

    def send_invite(self, u: dict, link: str, by_name: str = "Ben"):
        hello = (" " + u["name"]) if u["name"] else ""
        if lang_of(u.get("lang")) == "en":
            return self.mail.send(u["email"], "Invitation to the portrait editor",
                                  f"Hello{hello}\n\n"
                                  f"{by_name} invites you to the portrait editor of Looking Portrait. There you turn a photo "
                                  f"into a portrait that follows the mouse with its eyes.\n\n"
                                  f"Log in here:\n\n{link}\n\n"
                                  f"The link is valid for {INVITE_DAYS} days and only once. Later you log in with your email address "
                                  f"and get a new link each time.\n\nLooking Portrait\n", button="Accept invitation", lang="en")
        self.mail.send(u["email"], "Einladung zum Portrait-Editor",
                       f"Hallo{hello}\n\n"
                       f"{by_name} lädt dich zum Portrait-Editor von Looking Portrait ein. Dort machst du aus einem Foto "
                       f"ein Portrait, das der Maus mit den Augen folgt.\n\n"
                       f"Hier anmelden:\n\n{link}\n\n"
                       f"Der Link gilt {INVITE_DAYS} Tage und nur einmal. Später meldest du dich mit deiner E-Mail-Adresse an "
                       f"und bekommst jedes Mal einen neuen Link.\n\nLooking Portrait\n", button="Einladung annehmen")

    # ---- sessions: cookie lp_session=u-<id>.<gen>.<exp>.<sig>
    def session(self, uid: str, days: int) -> str:
        u = self.db["users"].get(uid) or {}
        body = f"u-{uid}.{u.get('gen', 1)}.{int(now()) + days * 86400}"
        return body + "." + hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()

    def from_cookie(self, cookie_header: str | None) -> dict | None:
        m = re.search(r"(?:^|;\s*)lp_session=(u-([0-9a-f]{12})\.(\d+)\.(\d+))\.([0-9a-f]{64})", cookie_header or "")
        if not m or int(m[4]) < now():
            return None
        if not hmac.compare_digest(m[5], hmac.new(self.key, m[1].encode(), hashlib.sha256).hexdigest()):
            return None
        u = self.db["users"].get(m[2])
        if not u or not u["active"] or str(u.get("gen", 1)) != m[3]:
            return None
        return self.user(m[2])

    # ---- usage
    def record(self, uid: str, label: str, device: str, seconds: float, usd: float, **more):
        """more = page, head, state of the job: for the admin's numbers (lookingportrait/stats.py)."""
        line = json.dumps({"t": round(now()), "uid": uid, "label": label, "device": device,
                           "seconds": round(seconds), "usd": round(usd, 4), **{k: v for k, v in more.items() if v}})
        with self.lock, open(self.usage_path, "a") as f:
            f.write(line + "\n")

    def usage(self, since: float = 0) -> dict:
        """{uid: {"gpu_usd", "gpu_s", "cpu_s", "jobs"}} for jobs that ended after `since`."""
        out: dict[str, dict] = {}
        try:
            lines = self.usage_path.read_text().splitlines()
        except OSError:
            lines = []
        for ln in lines:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("t", 0) < since:
                continue
            o = out.setdefault(r["uid"], {"gpu_usd": 0.0, "gpu_s": 0, "cpu_s": 0, "jobs": 0})
            o["jobs"] += 0 if r.get("retry") else 1  # a failed GPU job that ran again on the server: one job, not two
            if r.get("device") == "gpu":
                o["gpu_usd"] += r.get("usd", 0)
                o["gpu_s"] += r.get("seconds", 0)
            else:
                o["cpu_s"] += r.get("seconds", 0)
        for o in out.values():
            o["gpu_usd"] = round(o["gpu_usd"], 3)
        return out

    def month_gpu_usd(self, uid: str) -> float:
        return self.usage(month_start()).get(uid, {}).get("gpu_usd", 0.0)

    def gpu_refused(self, uid: str, running_usd: float = 0.0) -> str | None:
        """Why this account may not start a GPU job now (None = ok)."""
        u = self.user(uid)
        if not u or u["role"] == "admin":
            return None
        if not u["gpu"]:
            return "GPU ist für dein Konto nicht freigeschaltet. Bitte «Server» wählen."
        lim = u["gpu_limit_usd"]
        if lim and self.month_gpu_usd(uid) + running_usd >= lim:
            return f"Dein GPU-Guthaben für diesen Monat ({lim:.2f} USD) ist aufgebraucht. Bitte «Server» wählen."
        return None
