"""Free trial and payment for accounts that signed up themselves (plan "trial").

What a trial account gets for free, and what a payment unlocks (per head, one-time, PRICE_HEAD_CHF):
The person chooses the currency: CHF, EUR or USD (env CURRENCIES). The NUMBER is the same in each (7 CHF = 7 EUR = 7 USD).

  free (not unlocked)                         unlocked
  ------------------------------------------  -------------------------------------------
  FREE_HEADS head(s) at a time (default 3)    this head no longer counts, so a new free one can be made
  demo link with a small watermark            demo link without watermark
  no embed code, no ZIP, no loading from      2 lines of embed code, ZIP, other web pages may load the
  other web pages (no CORS, no iframe)        files (CORS)
  video with a watermark                      video without watermark (made at once from the kept clean file)
  TRIAL_RENDERS jobs per month (default 6)    +10 jobs per month and +1 USD GPU per month for each unlocked head

Team pack: PACK_HEADS portraits (default 10) for PRICE_PACK_CHF (default 50) in ONE payment. The portrait the person
is on is unlocked at once; the others are kept on the account ("credits") and each later «Freischalten» uses one of
them, without a payment page. PACK_HEADS=0 turns the pack off.

Accounts the admin invited (plan "friend") and the admin have no limits: nothing changes for them.
The admin can also unlock heads by hand (accounts page) or set the plan of an account to "friend".

Payment runs over Payrexx (https://developers.payrexx.com): we make a "Gateway" (a payment page) for one order and
send the person there. Payrexx then calls POST /pay/hook (webhook) and sends the person back to /pay/back. In both
cases we ask the Payrexx API for the state of the gateway, so a faked call unlocks nothing.

Env: PAYREXX_INSTANCE (the name in <name>.payrexx.com), PAYREXX_API_KEY (API secret), optional PAYREXX_WEBHOOK_KEY
(signing key of the webhook), PRICE_HEAD_CHF, CURRENCIES (default "CHF,EUR,USD"; the first is the default), PACK_HEADS, PRICE_PACK_CHF, FREE_HEADS, TRIAL_RENDERS, TRIAL_GPU_USD.

File under --data:  .orders.json  {id: {"uid", "head", "chf", "currency", "gateway", "state": "open"|"paid", "created", "paid_at"}}
  "chf" is the amount in the order's "currency" (the name is from the time with CHF only; no "currency" = CHF).
  an order of a team pack also has "pack": <portraits>; a portrait unlocked from a pack is an entry with
  "credit": true, "chf": 0, "state": "paid" (no gateway), so the statistics know it was paid for.
"""
import hashlib
import hmac
import json
import os
import shutil
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .accounts import HEAD, month_start

ORDER = re.compile(r"lp-[0-9a-f]{16}")
API = "https://api.payrexx.com/v1.19"
PAID_RENDERS = 10  # more jobs per month for each unlocked head
PAID_GPU_USD = 1.0  # more GPU money per month for each unlocked head
WATERMARK = "lookingportrait.com"
CURRENCIES = ("CHF", "EUR", "USD")  # what a person can pay in; the number is the same in each


class Refused(Exception):
    """A limit of the free trial was reached. The text goes to the person (HTTP 402)."""


class Billing:
    def __init__(self, data: Path, accounts, env=os.environ):
        self.data, self.accounts = data, accounts
        self.path = data / ".orders.json"
        self.instance = (env.get("PAYREXX_INSTANCE") or "").strip()
        self.key = (env.get("PAYREXX_API_KEY") or "").strip()
        self.hook_key = (env.get("PAYREXX_WEBHOOK_KEY") or "").strip()
        self.price = round(float(env.get("PRICE_HEAD_CHF") or 7), 2)
        want = [c.strip().upper() for c in (env.get("CURRENCIES") or ",".join(CURRENCIES)).split(",")]
        self.currencies = [c for c in dict.fromkeys(want) if c in CURRENCIES] or ["CHF"]
        self.pack_heads = int(env.get("PACK_HEADS") or 10)
        self.pack_price = round(float(env.get("PRICE_PACK_CHF") or 50), 2)
        if self.pack_heads < 2 or self.pack_price <= 0:
            self.pack_heads = 0  # no team pack
        self.free_heads = int(env.get("FREE_HEADS") or 3)
        self.trial_renders = int(env.get("TRIAL_RENDERS") or 6)
        self.lock = threading.RLock()

    @property
    def on(self) -> bool:
        return bool(self.instance and self.key)

    # ---- who is limited, what is unlocked
    @staticmethod
    def limited(u: dict | None) -> bool:
        return bool(u) and u.get("role") != "admin" and u.get("plan") == "trial"

    def head_paid(self, u: dict | None, name: str, variant_of: str | None = None) -> bool:
        if not self.limited(u):
            return True
        paid = u.get("paid") or []
        return name.removesuffix("-preview") in paid or bool(variant_of and variant_of in paid)

    def owner_of(self, d: Path) -> dict | None:
        """The account a folder under data/users/<id>/ belongs to (None: the admin's own folder, or a deleted account)."""
        try:
            parts = d.resolve().relative_to(self.data.resolve()).parts
        except ValueError:
            return None
        return self.accounts.user(parts[1]) if len(parts) > 2 and parts[0] == "users" else None

    def dir_paid(self, d: Path) -> bool:
        """Is the head in this export folder unlocked? (For the public demo link, where nobody is logged in.)"""
        u = self.owner_of(d)
        if not self.limited(u):
            return True
        try:
            v = json.loads((d / "manifest.json").read_text(encoding="utf-8")).get("variant_of")
        except (OSError, ValueError):
            v = None
        return self.head_paid(u, d.name, v)

    @staticmethod
    def photo_of(dist: Path, head: str) -> str:
        """The photo name (file name without ending) a head was made from. Variants share the photo of their first head."""
        try:
            photo = (json.loads((dist / head / "manifest.json").read_text(encoding="utf-8")).get("settings") or {}).get("photo")
        except (OSError, ValueError):
            photo = None
        return Path(photo).stem if photo else head

    def photo_paid(self, u: dict | None, dist: Path, photo: str) -> bool:
        """Is a head made from this photo unlocked? (Videos are made from the photo.)"""
        if not self.limited(u):
            return True
        paid = u.get("paid") or []
        return photo in paid or any(self.photo_of(dist, h) == photo for h in paid)

    def unpaid_heads(self, u: dict, dist: Path) -> list[str]:
        out = []
        for m in sorted(dist.glob("*/manifest.json")):
            n = m.parent.name
            if not HEAD.match(n) or n.endswith("-preview"):
                continue
            try:
                v = json.loads(m.read_text(encoding="utf-8")).get("variant_of")
            except (OSError, ValueError):
                v = None
            if not self.head_paid(u, n, v):
                out.append(n)
        return out

    def currency(self, u: dict | None = None, wish: str | None = None) -> str:
        """The currency for this person: the wish (what the page sent), else the one kept on the account, else the first."""
        for c in (wish, (u or {}).get("currency")):
            c = (c or "").strip().upper() if isinstance(c, str) else ""
            if c in self.currencies:
                return c
        return self.currencies[0]

    # ---- limits of the trial
    def new_head_refused(self, u: dict | None, dist: Path, name: str, making: set[str] = frozenset(),
                         currency: str | None = None) -> str | None:
        """Why this account may not make one more head now (None = ok). making = heads of its waiting/running jobs."""
        if not self.limited(u) or (dist / name).exists() or self.head_paid(u, name):
            return None
        free = set(self.unpaid_heads(u, dist)) | {h.removesuffix("-preview") for h in making if h and not self.head_paid(u, h)}
        if len(free) < self.free_heads:
            return None
        one, cur = self.free_heads == 1, self.currency(u, currency)
        if one:
            return (f"Gratis ist 1 Portrait dabei («{sorted(free)[0]}»). "
                    f"Schalte es frei ({cur} {self.price_text}), dann kannst du ein neues machen. Oder lösche es zuerst.")
        return (f"Gratis sind {self.free_heads} Portraits zum Testen dabei. Du hast schon {len(free)}. "
                f"Schalte eines frei ({cur} {self.price_text}) oder lösche eines, dann kannst du ein neues machen.")

    def job_refused(self, u: dict | None, active: int = 0) -> str | None:
        """Why this account may not start one more job this month (None = ok). active = its waiting/running jobs."""
        if not self.limited(u):
            return None
        limit = self.trial_renders + PAID_RENDERS * len(u.get("paid") or [])
        used = self.accounts.usage(month_start()).get(u["id"], {}).get("jobs", 0) + active
        if used < limit:
            return None
        return (f"Du hast diesen Monat schon {used} Mal etwas erstellt. Mehr geht im Gratis-Test nicht. "
                f"Schalte ein Portrait frei, dann geht es weiter. Oder schreib uns: hello@lookingportrait.com")

    @staticmethod
    def money(chf: float) -> str:
        return f"{chf:.2f}".replace(".00", "")

    @property
    def price_text(self) -> str:
        return self.money(self.price)

    def info(self, u: dict, dist: Path) -> dict:
        """For /api/me: what the page shows about trial and payment."""
        jobs = {}
        if self.limited(u):  # shown to the person, so the limits are no surprise
            jobs = {"jobs_used": self.accounts.usage(month_start()).get(u["id"], {}).get("jobs", 0),
                    "jobs_limit": self.trial_renders + PAID_RENDERS * len(u.get("paid") or [])}
        return {**jobs, "plan": u.get("plan"), "trial": self.limited(u), "paid": list(u.get("paid") or []),
                "free_heads": self.free_heads, "price_chf": self.price, "price": self.price_text, "pay": self.on,
                "currencies": list(self.currencies), "currency": self.currency(u) if (u or {}).get("currency") else None,
                "credits": int(u.get("credits") or 0) if self.limited(u) else 0,
                "pack": {"heads": self.pack_heads, "price": self.money(self.pack_price),
                         "each": self.money(self.pack_price / self.pack_heads)} if self.pack_heads else None,
                "unpaid": self.unpaid_heads(u, dist) if self.limited(u) else []}

    # ---- orders
    def _orders(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def _write(self, d: dict):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1))
        os.replace(tmp, self.path)

    def http(self, method: str, path: str, body: dict | None = None) -> dict:
        """One call to the Payrexx API. A test swaps this for a fake."""
        req = urllib.request.Request(f"{API}/{path}?instance={self.instance}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-API-KEY": self.key, "Content-Type": "application/json",
                                              "Accept": "application/json", "User-Agent": "looking-portrait-editor"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Payrexx {e.code}: {e.read().decode(errors='replace')[:300]}") from e
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise RuntimeError(f"Payrexx nicht erreichbar: {e}") from e

    def buy(self, u: dict, head: str, base_url: str, lang: str = "de", pack: bool = False,
            currency: str | None = None) -> str:
        """Starts the payment for one head, or for a team pack (this head and more to unlock later).
        Returns the address of the payment page."""
        if not self.on:
            raise Refused("Bezahlen ist noch nicht eingerichtet. Schreib uns: hello@lookingportrait.com")
        if pack and not self.pack_heads:
            raise Refused("Das Team-Paket gibt es im Moment nicht.")
        oid, cur = "lp-" + secrets.token_hex(8), self.currency(u, currency)
        price = self.pack_price if pack else self.price
        cents = round(price * 100)
        back = f"{base_url}/pay/back?o={oid}"
        res = self.http("POST", "Gateway/", {
            "amount": cents, "currency": cur, "referenceId": oid, "sku": "pack" if pack else "head",
            "purpose": ((f"Looking Portrait: team pack, {self.pack_heads} portraits" if lang == "en"
                         else f"Looking Portrait: Team-Paket, {self.pack_heads} Portraits") if pack else
                        f"Looking Portrait: unlock portrait «{head}»" if lang == "en"
                        else f"Looking Portrait: Portrait «{head}» freischalten"),
            "successRedirectUrl": back, "failedRedirectUrl": back + "&r=failed", "cancelRedirectUrl": back + "&r=cancel",
            "validity": 60, "language": "EN" if lang == "en" else "DE", "fields": {"email": {"value": u.get("email") or ""}}})
        try:
            g = res["data"][0]
            link, gid = g["link"], g["id"]
        except (KeyError, IndexError, TypeError) as e:
            raise RuntimeError(f"Payrexx: unerwartete Antwort {str(res)[:200]}") from e
        with self.lock:
            d = self._orders()
            d[oid] = {"uid": u["id"], "head": head, "chf": price, "cents": cents, "currency": cur, "gateway": gid, "state": "open",
                      "created": round(time.time()), **({"pack": self.pack_heads} if pack else {})}
            self._write(d)
        if u.get("currency") != cur:  # the next time, and the texts about the price, use it
            self.accounts.update(u["id"], {"currency": cur})
        return link

    def use_credit(self, u: dict, head: str) -> bool:
        """Unlocks a head with one portrait of the team pack (no payment page). False when the pack is used up."""
        if not self.accounts.take_credit(u["id"]):
            return False
        with self.lock:
            d = self._orders()
            now = round(time.time())
            d["lp-" + secrets.token_hex(8)] = {"uid": u["id"], "head": head, "chf": 0, "cents": 0, "credit": True,
                                               "state": "paid", "created": now, "paid_at": now}
            self._write(d)
        self.unlock(u["id"], head)
        return True

    def order(self, oid: str) -> dict | None:
        return self._orders().get(oid) if ORDER.fullmatch(oid or "") else None

    def confirm(self, oid: str, trusted: bool = False) -> bool:
        """True when this order is paid. Asks Payrexx (or trusted=True: a signed webhook said so) and unlocks the head once."""
        o = self.order(oid)
        if not o:
            return False
        if o["state"] == "paid":
            return True
        if not trusted:
            try:
                g = self.http("GET", f"Gateway/{o['gateway']}/")["data"][0]
            except (RuntimeError, KeyError, IndexError, TypeError) as e:
                print("Payrexx-Fehler:", e, flush=True)
                return False
            if g.get("status") != "confirmed" or int(g.get("amount") or 0) < o["cents"] or not same_currency(g, o):
                return False
        with self.lock:
            d = self._orders()
            if d[oid]["state"] == "paid":
                return True
            d[oid].update(state="paid", paid_at=round(time.time()))
            self._write(d)
        new = self.unlock(o["uid"], o["head"])
        if o.get("pack"):  # the rest of the pack waits on the account (all of it when this head was unlocked meanwhile)
            self.accounts.add_credits(o["uid"], int(o["pack"]) - (1 if new else 0))
        return True

    def unlock(self, uid: str, head: str) -> bool:
        """True when the head was not unlocked before."""
        new = self.accounts.add_paid(uid, head, gpu_plus=PAID_GPU_USD)
        try:
            space = self.accounts.space(uid)
            clean_videos(space, self.photo_of(space / "dist", head))
        except OSError as e:
            print("Video ohne Wasserzeichen ging nicht:", e, flush=True)
        return new

    def hook(self, raw: bytes, signature: str | None) -> bool | None:
        """A webhook call from Payrexx. None = wrong signature. Else True (something was unlocked) or False."""
        signed = False
        if self.hook_key:
            want = hmac.new(self.hook_key.encode(), raw, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(want, (signature or "").strip().lower()):
                return None
            signed = True
        text = raw.decode(errors="replace")
        trusted = set()
        if signed:  # the signed JSON itself says what is paid
            try:
                t = json.loads(text).get("transaction") or {}
                ref = t.get("referenceId") or (t.get("invoice") or {}).get("referenceId") or ""
                o = self.order(ref)
                if o and t.get("status") == "confirmed" and int(t.get("amount") or 0) >= o["cents"] and same_currency(t, o):
                    trusted.add(ref)
            except (ValueError, AttributeError, TypeError):
                pass
        # sorted: plain list() must give the same order on every run
        return any([self.confirm(oid, oid in trusted) for oid in sorted(set(ORDER.findall(text)))])


def same_currency(got: dict, o: dict) -> bool:
    """Payrexx names the currency of a gateway or transaction (a text, or {"alpha3": ...} in an invoice). When it
    does, it must be the one of the order: 7 of a cheaper currency must not unlock an order made in another."""
    c = got.get("currency") or (got.get("invoice") or {}).get("currency")
    if isinstance(c, dict):
        c = c.get("alpha3") or c.get("code")
    return not c or str(c).upper() == (o.get("currency") or "CHF")


def clean_videos(space: Path, photo: str):
    """After the payment: every video made from this photo that has a watermark gets its kept clean file."""
    for s in (space / "driver" / "series").glob("*/video/settings.json"):
        try:
            v = json.loads(s.read_text())
        except (OSError, ValueError):
            continue
        clean = Path(v.get("clean") or "")
        if v.get("photo") != photo or not v.get("clean") or not clean.is_file():
            continue
        os.replace(clean, s.parent / v["file"])
        v.pop("clean")
        v["watermark"] = False
        s.write_text(json.dumps(v, indent=1))
        # portraits that play this video on a trigger have their own copy of the file: it gets the clean one too
        for man in (space / "dist").glob("*/manifest.json"):
            try:
                mv = json.loads(man.read_text(encoding="utf-8")).get("video") or {}
            except (OSError, ValueError):
                continue
            if mv.get("series") == s.parent.parent.name and mv.get("file"):
                shutil.copy2(s.parent / v["file"], man.parent / mv["file"])
