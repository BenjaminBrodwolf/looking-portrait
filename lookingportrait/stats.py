"""Numbers for the admin (web/stats.html): sign-ups, logins, portraits, payments, jobs and costs per day.

Where the numbers come from:
  .events.jsonl    written here. One line per event: {"t", "ev", "uid", ...}
                     start    the day counting began (first line)
                     signup   a new account ("kind": "signup" = made it itself, "invite" = invited by the admin)
                     login    somebody logged in (email link, or the admin's password)
                     seen     an account used the editor on this day (one line per account and day)
                     deleted  the admin deleted an account
                   "adm": true marks the admin's own lines. "old": true marks lines made from older data at the start.
  .usage.jsonl     one line per finished job (lookingportrait/accounts.py): kind of job, GPU cost
  .orders.json     payments (lookingportrait/billing.py)
  .accounts.json   the accounts and their unlocked portraits
  .support.json    the support chat
  dist/*/manifest.json of each account: the portraits that exist now
  .visits.jsonl    page views of the public web site, with country (lookingportrait/visits.py)

Days are days in Europe/Zurich (env STATS_TZ). Only small files are read (manifest.json), so no file has to come
back from the S3 bucket for the numbers.
"""
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import i18n
from .accounts import ADMIN, HEAD, month_start
from .visits import Visits

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(os.environ.get("STATS_TZ") or "Europe/Zurich")
except Exception:  # noqa: BLE001  (no time zone data on this machine)
    TZ = timezone(timedelta(hours=1))

JOB_KINDS = ("portrait", "video", "other")


def day_of(t: float) -> str:
    return datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d")


def job_kind(r: dict) -> str:
    """What a line of .usage.jsonl made: "new" (a new portrait), "probe" (quick sample), "render" (made again),
    "video", "raster" (7x7 from a reference video) or "3d"."""
    label, page = r.get("label") or "", r.get("page")
    if page == "driver" or (not page and (": Video " in label or label.endswith(("Vorschau 9", "alle 49")))):
        return "video" if ": Video " in label else "raster"
    if "schnelle Probe" in label:
        return "probe"
    if "neues Portrait" in label:
        return "new"
    if "neu erstellen" in label:
        return "render"
    return "3d" if page in ("3d", None) and "3D" in label else "render"


def _lines(path: Path) -> list[dict]:
    try:
        raw = path.read_text().splitlines()
    except OSError:
        return []
    out = []
    for ln in raw:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("t"), (int, float)):
            out.append(r)
    return out


class Stats:
    def __init__(self, data: Path, accounts, billing=None, support=None, geo: bool = False):
        self.data, self.accounts, self.billing, self.support = data, accounts, billing, support
        self.visits = Visits(data, day_of, geo=geo)  # visitors of the web site (geo: fetch the country data)
        self.path = data / ".events.jsonl"
        self.lock = threading.RLock()
        self.today: tuple[str, set] = ("", set())  # accounts already noted as «seen» today
        if not self.path.exists():
            self._first()
        else:  # after a restart: do not note the same account twice on one day
            d = day_of(time.time())
            self.today = (d, {e.get("uid") for e in _lines(self.path) if e.get("ev") == "seen" and day_of(e["t"]) == d})

    # ---- writing
    def _first(self):
        """Counting starts now. What the older files still know goes in as events marked "old"."""
        ev = []
        for uid, u in self.accounts.db["users"].items():
            adm = u.get("role") == "admin"
            kind = "signup" if u.get("invited_by") == "signup" else "invite"
            ev.append({"t": round(u.get("created") or 0), "ev": "signup", "uid": uid, "kind": kind, "old": True, **({"adm": True} if adm else {})})
            if u.get("last_login"):  # only the last login of each account is known
                ev.append({"t": round(u["last_login"]), "ev": "login", "uid": uid, "old": True, **({"adm": True} if adm else {})})
        ev.sort(key=lambda e: e["t"])
        ev.append({"t": round(time.time()), "ev": "start"})
        with self.lock, open(self.path, "a") as f:
            f.write("".join(json.dumps(e) + "\n" for e in ev))

    def log(self, ev: str, uid: str = "", **more):
        u = self.accounts.user(uid) if uid else None
        line = {"t": round(time.time()), "ev": ev, "uid": uid, **more}
        if uid == ADMIN or (u and u.get("role") == "admin"):
            line["adm"] = True
        try:
            with self.lock, open(self.path, "a") as f:
                f.write(json.dumps(line) + "\n")
        except OSError as e:  # numbers must never stop the editor
            print("Statistik-Fehler:", e, flush=True)

    def seen(self, uid: str):
        """An account uses the editor now: one «seen» line per account and day."""
        d = day_of(time.time())
        with self.lock:
            if self.today[0] != d:
                self.today = (d, set())
            if uid in self.today[1]:
                return
            self.today[1].add(uid)
        self.log("seen", uid)

    # ---- reading
    def _heads(self, uid: str) -> list[dict]:
        """The portraits an account has now (no quick samples, no trash)."""
        out = []
        dist = self.accounts.space(uid) / "dist" if uid != ADMIN else self.data / "dist"
        for m in sorted(dist.glob("*/manifest.json")):
            n = m.parent.name
            if not HEAD.match(n) or n.endswith("-preview"):
                continue
            try:
                man = json.loads(m.read_text(encoding="utf-8"))
                at = (man.get("render") or {}).get("at")
                t = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() if at else m.stat().st_mtime
            except (OSError, ValueError, TypeError, AttributeError):
                man, t = {}, 0
            out.append({"head": n, "variant_of": man.get("variant_of") if isinstance(man, dict) else None, "t": t})
        return out

    def report(self, days: int = 30, now: float | None = None) -> dict:
        now = now or time.time()
        days = max(1, min(366, int(days)))
        end = datetime.fromtimestamp(now, TZ).date()
        dates = [(end - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
        idx = {d: i for i, d in enumerate(dates)}
        names = ("signups_self", "signups_invite", "logins", "active", "portraits", "paid", "chf",
                 "jobs_portrait", "jobs_video", "jobs_other", "jobs_failed", "gpu_usd", "messages")
        series = {k: [0] * days for k in names}

        def add(key, t, n=1):
            i = idx.get(day_of(t))
            if i is not None:
                series[key][i] += n
            return i is not None

        users = {uid: self.accounts.user(uid) for uid in self.accounts.db["users"]}
        admins = {ADMIN} | {uid for uid, u in users.items() if u["role"] == "admin"}
        customers = {uid: u for uid, u in users.items() if uid not in admins}

        # ---- events: sign-ups, logins, active accounts
        events = _lines(self.path)
        start = next((e["t"] for e in events if e.get("ev") == "start"), now)
        active_days: dict[str, set] = {}  # day -> accounts
        last_seen: dict[str, float] = {}
        tot = {"signups": 0, "logins": 0, "deleted": 0}
        for e in events:
            ev, uid = e.get("ev"), e.get("uid") or ""
            if e.get("adm") or uid in admins:
                continue
            if ev == "signup":
                tot["signups"] += 1
                add("signups_self" if e.get("kind") == "signup" else "signups_invite", e["t"])
            elif ev == "login":
                tot["logins"] += 1
                add("logins", e["t"])
            elif ev == "deleted":
                tot["deleted"] += 1
            if ev in ("login", "seen", "signup") and uid:
                active_days.setdefault(day_of(e["t"]), set()).add(uid)
                last_seen[uid] = max(last_seen.get(uid, 0), e["t"])
        for d, who in active_days.items():
            if d in idx:
                series["active"][idx[d]] = len(who)

        def active_in(n: int) -> int:
            lim = now - n * 86400
            return sum(1 for t in last_seen.values() if t >= lim)  # also accounts that are deleted since

        # ---- jobs: what was made, what the GPU cost
        usage = _lines(self.accounts.usage_path)
        month = month_start(now)
        made: dict[tuple, float] = {}  # (uid, head) -> time of its first «new portrait» job
        per: dict[str, dict] = {}  # uid -> jobs, gpu
        jobs_tot = {"new": 0, "probe": 0, "render": 0, "video": 0, "raster": 0, "3d": 0, "failed": 0}
        gpu = {"total": 0.0, "month": 0.0, "period": 0.0, "admin_total": 0.0, "admin_month": 0.0, "gpu_s": 0, "cpu_s": 0,
               "jobs": 0, "cpu_jobs": 0, "retry": 0}  # where the customers' jobs ran; retry = GPU failed, ran again on the server
        for r in usage:
            uid, kind, usd = r.get("uid") or "", job_kind(r), float(r.get("usd") or 0)
            is_gpu = r.get("device") == "gpu"
            if uid in admins:
                if is_gpu:
                    gpu["admin_total"] += usd
                    gpu["admin_month"] += usd if r["t"] >= month else 0
                continue
            failed = r.get("state") not in (None, "done")
            p = per.setdefault(uid, {"jobs": 0, "gpu_usd": 0.0})
            p["jobs"] += 0 if r.get("retry") else 1
            gpu["jobs" if is_gpu else "cpu_jobs"] += 1
            if is_gpu:
                p["gpu_usd"] += usd
                gpu["total"] += usd
                gpu["month"] += usd if r["t"] >= month else 0
                gpu["gpu_s"] += r.get("seconds") or 0
                if add("gpu_usd", r["t"], usd):
                    gpu["period"] += usd
            else:
                gpu["cpu_s"] += r.get("seconds") or 0
            if r.get("retry"):  # the GPU failed and the server made it: not a failed job for the customer
                gpu["retry"] += 1
                continue
            if failed:
                jobs_tot["failed"] += 1
                add("jobs_failed", r["t"])
                continue
            jobs_tot[kind] += 1
            add("jobs_video" if kind == "video" else "jobs_portrait" if kind in ("new", "probe", "render") else "jobs_other", r["t"])
            if "neues Portrait" in (r.get("label") or ""):  # also when it began as a quick sample
                head = (r.get("head") or (r.get("label") or "").split(":")[0]).removesuffix("-preview")
                made.setdefault((uid, head), r["t"])
        for (uid, head), t in made.items():
            add("portraits", t)

        # ---- payments
        orders = self.billing._orders() if self.billing else {}
        paid_orders: dict[str, list] = {}  # uid -> [order]
        money = {"total": 0.0, "month": 0.0, "period": 0.0, "count": 0, "open": 0, "open_uids": set(), "tried": set()}
        by_cur: dict[str, dict] = {}  # a person pays in CHF, EUR or USD (same number); the sums above add the numbers
        for o in orders.values():
            money["tried"].add(o.get("uid"))
            if o.get("state") != "paid":
                if now - (o.get("created") or 0) < 30 * 86400:
                    money["open"] += 1
                    money["open_uids"].add(o.get("uid"))
                continue
            chf, t = float(o.get("chf") or 0), o.get("paid_at") or o.get("created") or 0
            paid_orders.setdefault(o.get("uid"), []).append(o)
            if o.get("credit"):  # a portrait unlocked from a team pack: the money came with the pack's order
                continue
            money["total"] += chf
            c = by_cur.setdefault(o.get("currency") or "CHF", {"total": 0.0, "month": 0.0, "count": 0})
            c["total"], c["count"], c["month"] = c["total"] + chf, c["count"] + 1, c["month"] + (chf if t >= month else 0)
            money["count"] += 1
            money["month"] += chf if t >= month else 0
            add("paid", t)
            if add("chf", t, chf):
                money["period"] += chf

        # ---- the portraits that exist now, and who paid for which
        portraits, rows = [], []
        count = {"paid": 0, "gift": 0, "unpaid": 0, "invited": 0}
        for uid, u in sorted(customers.items(), key=lambda kv: kv[1].get("created") or 0):
            heads = self._heads(uid)
            trial = u.get("plan") == "trial"
            unlocked = set(u.get("paid") or [])
            bought = {o["head"]: o for o in paid_orders.get(uid, [])}
            spare = [o for h, o in bought.items() if h not in {x["head"] for x in heads}]  # paid, then renamed
            mine = {"paid": 0, "gift": 0, "unpaid": 0, "invited": 0}
            for h in heads:
                n, chf, paid_at, cur = h["head"], None, None, None
                if not trial:
                    status = "invited"
                elif n in unlocked or (h["variant_of"] and h["variant_of"] in unlocked):
                    o = bought.get(n)
                    if not o and n in unlocked and h["variant_of"] not in bought and spare:
                        o = spare.pop(0)  # paid under its old name
                    if o:  # the money counts once, on the portrait that was bought (not on its variants)
                        chf, paid_at, cur = o.get("chf"), o.get("paid_at"), o.get("currency") or "CHF"
                    status = "paid" if o or h["variant_of"] in bought else "gift"
                else:
                    status = "unpaid"
                mine[status] += 1
                count[status] += 1
                portraits.append({"uid": uid, "who": u["name"] or u["email"], "head": n, "variant_of": h["variant_of"],
                                  "created": round(made.get((uid, n)) or h["t"]), "status": status, "chf": chf, "currency": cur,
                                  "paid_at": paid_at})
            chf_sum = sum(float(o.get("chf") or 0) for o in paid_orders.get(uid, []))
            paid_in: dict[str, float] = {}
            for o in paid_orders.get(uid, []):
                if not o.get("credit"):
                    k = o.get("currency") or "CHF"
                    paid_in[k] = round(paid_in.get(k, 0) + float(o.get("chf") or 0), 2)
            p = per.get(uid, {})
            rows.append({"id": uid, "who": u["name"] or u["email"], "email": u["email"], "plan": u.get("plan"), "active": u["active"],
                         "created": u.get("created"), "last": max(last_seen.get(uid, 0), u.get("last_login") or 0) or None,
                         "portraits": len(heads), **mine, "chf": round(chf_sum, 2), "paid_in": paid_in, "jobs": p.get("jobs", 0),
                         "gpu_usd": round(p.get("gpu_usd", 0), 3)})
        portraits.sort(key=lambda p: -p["created"])

        # ---- support chat
        chat = {"threads": 0, "messages": 0, "unread": 0}
        for uid, th in (self.support.db if self.support else {}).items():
            msgs = [m for m in th.get("msgs", []) if m.get("by") == "user"]
            if th.get("msgs"):
                chat["threads"] += 1
            chat["messages"] += len(msgs)
            for m in msgs:
                add("messages", m["t"])
        if self.support:
            chat["unread"] = self.support.unread_admin()

        # ---- from sign-up to payment (accounts that signed up themselves)
        trial = {uid for uid, u in customers.items() if u.get("plan") == "trial"}
        with_head = {r["id"] for r in rows if r["portraits"]} | {uid for uid, _ in made}
        buyers = {uid for uid in paid_orders if uid in trial}
        funnel = [len(trial), len(trial & with_head), len(trial & (money["tried"] | buyers)), len(buyers)]

        for k in ("chf", "gpu_usd"):
            series[k] = [round(v, 2) for v in series[k]]
        # ---- visitors of the web site, per country and language
        web = self.visits.report(dates, set(i18n.langs()) - {"en"})
        series.update(web.pop("series"))
        return {
            "tz": str(TZ), "days": dates, "start": round(start), "series": series,
            "period": {**{k: round(sum(series[k]), 2) for k in names if k != "active"},
                       "signups": sum(series["signups_self"]) + sum(series["signups_invite"]),
                       "jobs": sum(sum(series[k]) for k in ("jobs_portrait", "jobs_video", "jobs_other")),
                       "active": len({u for d, who in active_days.items() if d in idx for u in who})},
            "now": {
                "accounts": len(customers), "trial": len(trial), "invited": len(customers) - len(trial),
                "locked": sum(1 for u in customers.values() if not u["active"]), "deleted": tot["deleted"],
                "active_today": len(active_days.get(dates[-1], ())), "active_7": active_in(7), "active_30": active_in(30),
                "portraits": len(portraits), **{"p_" + k: v for k, v in count.items()},
                "portraits_admin": len(self._heads(ADMIN)), "portraits_made": len(made),
                "chf_total": round(money["total"], 2), "chf_month": round(money["month"], 2), "payments": money["count"],
                "revenue": {k: {"total": round(v["total"], 2), "month": round(v["month"], 2), "count": v["count"]}
                            for k, v in sorted(by_cur.items())},
                "orders_open": money["open"], "price_chf": self.billing.price if self.billing else None,
                "pay_on": bool(self.billing and self.billing.on),
                "gpu_usd_total": round(gpu["total"], 2), "gpu_usd_month": round(gpu["month"], 2),
                "gpu_usd_admin_total": round(gpu["admin_total"], 2), "gpu_usd_admin_month": round(gpu["admin_month"], 2),
                "gpu_min": round(gpu["gpu_s"] / 60), "cpu_min": round(gpu["cpu_s"] / 60),
                "gpu_jobs": gpu["jobs"], "cpu_jobs": gpu["cpu_jobs"], "gpu_retry": gpu["retry"],
                "gpu_usd_per_job": round(gpu["total"] / gpu["jobs"], 3) if gpu["jobs"] else None,
                "jobs": jobs_tot, "support": chat, "funnel": funnel,
                "conversion": round(100 * funnel[3] / funnel[0], 1) if funnel[0] else None,
            },
            "portraits": portraits[:500], "customers": rows, "web": web,
        }
