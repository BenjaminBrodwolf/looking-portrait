"""Visits of the public web site (lookingportrait.com), counted on our own server. For the admin's numbers (stats.py).

How it works:
  Every page of the web site sends one small message to the editor server when it opens (site/_build/build.py puts
  the script in; route POST /api/visit in edit.py). The message holds the address of the page and the site the
  person came from. Nothing is kept on the person's device: no cookie, no storage.
  The server finds the country from the IP address (Geo, below), then forgets the address. One line per page view
  goes into .visits.jsonl:  {"t": time, "c": "CH", "p": "/de/", "v": "a1b2c3d4e5f6", "r": "google.com"}
    c  country (2 letters, "" = not known)
    v  a mark for «the same visitor today»: a hash of a secret of the day + IP address + browser name.
       The secret (.visits-salt.json) is thrown away and made new every day. After that nobody can work out
       from the mark which IP address it was, and the same person gets a different mark the next day.
    r  the site the person came from (only the host name), "" = typed the address or not known
  Bots are left out (browser name, and the script does not run in most of them). The admin, logged in to the
  editor, is left out too.

Country data: «IP to Country Lite» by DB-IP (https://db-ip.com), licence CC BY 4.0 (commercial use is fine, the
name must be shown: see web/stats.html and NOTICE.md). The file (about 5 MB) is fetched once a month into
<data>/.geo/. Env GEO_DB_URL = another address with {month} (YYYY-MM), GEO_DB=off = no download.
"""
import array
import bisect
import gzip
import hashlib
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.request
from pathlib import Path

GEO_URL = "https://download.db-ip.com/free/dbip-country-lite-{month}.csv.gz"
BOT = re.compile(r"bot|crawl|spider|slurp|preview|lighthouse|headless|pagespeed|monitor|uptime|scan|fetch|curl|wget|python|"
                 r"java/|go-http|okhttp|axios|node|php|ruby|perl|libwww|httpclient|facebookexternalhit|whatsapp|telegram|"
                 r"slack|embedly|discord|skype|bingpreview|phantom|selenium|puppeteer|playwright", re.I)
PATH = re.compile(r"^/[A-Za-z0-9/_.\-]{0,120}$")
HOST = re.compile(r"^[a-z0-9.\-]{1,80}$")
MAX_PER_VISITOR = 200  # page views of one visitor on one day; more is not a person
MAX_PER_DAY = 100_000  # lines per day, so that nobody can fill the disk


class Geo:
    """IP address -> country, from the DB-IP file (lines: first address, last address, country)."""

    def __init__(self):
        self.v4, self.c4 = array.array("I"), []
        self.v6, self.c6 = array.array("Q"), []  # the first 64 bits are enough for a country
        self.month = ""

    def load(self, path: Path) -> bool:
        v4, c4, v6, c6, seen = array.array("I"), [], array.array("Q"), [], {}
        try:
            with gzip.open(path, "rt", encoding="ascii", errors="replace") as f:
                for ln in f:
                    a, _, rest = ln.partition(",")
                    cc = rest.rpartition(",")[2].strip().upper()
                    cc = seen.setdefault(cc, "" if cc in ("ZZ", "") else cc)
                    if ":" in a:
                        n = int.from_bytes(socket.inet_pton(socket.AF_INET6, a)[:8], "big")
                        if v6 and v6[-1] == n:
                            c6[-1] = cc
                        else:
                            v6.append(n)
                            c6.append(cc)
                    else:
                        v4.append(int.from_bytes(socket.inet_aton(a), "big"))
                        c4.append(cc)
        except (OSError, EOFError, ValueError) as e:
            print("Länder-Daten nicht lesbar:", path, e, flush=True)
            return False
        if len(v4) < 1000:
            return False
        self.v4, self.c4, self.v6, self.c6 = v4, c4, v6, c6
        return True

    def country(self, ip: str) -> str:
        try:
            if ":" in ip:
                raw = socket.inet_pton(socket.AF_INET6, ip.split("%")[0])
                if raw[:12] == b"\0" * 10 + b"\xff\xff":  # an IPv4 address written as IPv6
                    return self._find(self.v4, self.c4, int.from_bytes(raw[12:], "big"))
                return self._find(self.v6, self.c6, int.from_bytes(raw[:8], "big"))
            return self._find(self.v4, self.c4, int.from_bytes(socket.inet_aton(ip), "big"))
        except (OSError, ValueError):
            return ""

    @staticmethod
    def _find(starts, codes, n) -> str:
        i = bisect.bisect_right(starts, n) - 1
        return codes[i] if i >= 0 else ""


def _month(t: float, back: int = 0) -> str:
    y, m = time.gmtime(t)[:2]
    m -= back
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}"


class Visits:
    def __init__(self, data: Path, day_of, geo: bool | None = None):
        """day_of(t) -> "YYYY-MM-DD" (the day of the numbers, see stats.py). geo=False: no country data (tests)."""
        self.path, self.salt_path, self.geo_dir = data / ".visits.jsonl", data / ".visits-salt.json", data / ".geo"
        self.day_of = day_of
        self.lock = threading.RLock()
        self.geo = Geo()
        self.day, self.salt = "", ""
        self.count: dict[str, int] = {}  # mark of the visitor -> page views today
        self.lines = 0
        if geo is None:
            geo = (os.environ.get("GEO_DB") or "").lower() not in ("off", "0", "no")
        if geo:
            threading.Thread(target=self._keep_geo, daemon=True).start()

    # ---- country data
    def _keep_geo(self):
        """Load the file we have, fetch the file of this month when it is missing, look again every 12 hours."""
        while True:
            try:
                self._geo_step()
            except Exception as e:  # noqa: BLE001  (the numbers must never stop the editor)
                print("Länder-Daten:", e, flush=True)
            time.sleep(12 * 3600)

    def _geo_step(self, now: float | None = None):
        now = now or time.time()
        self.geo_dir.mkdir(parents=True, exist_ok=True)
        have = sorted(self.geo_dir.glob("country-*.csv.gz"))
        if have and self.geo.month != have[-1].name[8:15] and self.geo.load(have[-1]):
            self.geo.month = have[-1].name[8:15]
        url = os.environ.get("GEO_DB_URL") or GEO_URL
        for month in (_month(now), _month(now, 1)):  # the file of a new month comes a few days late
            if self.geo.month >= month:
                return
            target = self.geo_dir / f"country-{month}.csv.gz"
            tmp = target.with_suffix(".part")
            try:
                req = urllib.request.Request(url.format(month=month), headers={"User-Agent": "LookingPortrait"})
                with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                    while chunk := r.read(1 << 16):
                        f.write(chunk)
            except OSError as e:
                print(f"Länder-Daten {month}: nicht geholt ({e})", flush=True)
                tmp.unlink(missing_ok=True)
                continue
            fresh = Geo()
            if fresh.load(tmp):
                tmp.replace(target)
                fresh.month = month
                self.geo = fresh
                for old in have:
                    if old != target:
                        old.unlink(missing_ok=True)
                print(f"Länder-Daten {month} geladen ({len(fresh.v4) + len(fresh.v6)} Bereiche)", flush=True)
                return
            tmp.unlink(missing_ok=True)

    # ---- writing
    def _today(self, now: float):
        """A new day: a new secret, the old one is gone for good. After a restart: the secret and the counts of today."""
        d = self.day_of(now)
        if d == self.day:
            return
        self.day, self.count, self.lines = d, {}, 0
        try:
            s = json.loads(self.salt_path.read_text())
        except (OSError, ValueError):
            s = {}
        if s.get("day") == d and s.get("salt"):
            self.salt = s["salt"]
            for r in _read(self.path):
                if self.day_of(r["t"]) == d:
                    self.lines += 1
                    self.count[r.get("v") or ""] = self.count.get(r.get("v") or "", 0) + 1
        else:
            self.salt = secrets.token_hex(16)
            self.salt_path.write_text(json.dumps({"day": d, "salt": self.salt}))

    def hit(self, ip: str, agent: str, page: str, ref: str = "", now: float | None = None) -> bool:
        """One page view. False = not counted (bot, bad address, too many)."""
        now = now or time.time()
        agent = (agent or "")[:300]
        page = (page or "").split("?")[0].split("#")[0]
        if not agent or BOT.search(agent) or not PATH.match(page) or ".." in page:
            return False
        if not (page.endswith("/") or page.endswith(".html")):
            return False
        m = re.match(r"^https?://([^/:?#]+)", (ref or "").lower())
        host = m[1].removeprefix("www.") if m and HOST.match(m[1]) else ""
        try:
            with self.lock:
                self._today(now)
                v = hashlib.sha256(f"{self.salt}|{ip}|{agent}".encode()).hexdigest()[:12]
                if self.lines >= MAX_PER_DAY or self.count.get(v, 0) >= MAX_PER_VISITOR:
                    return False
                self.count[v] = self.count.get(v, 0) + 1
                self.lines += 1
                line = {"t": round(now), "c": self.geo.country(ip), "p": page, "v": v}
                if host:
                    line["r"] = host
                with open(self.path, "a") as f:
                    f.write(json.dumps(line) + "\n")
        except OSError as e:
            print("Besucher-Zähler:", e, flush=True)
            return False
        return True

    # ---- reading
    def report(self, dates: list[str], langs: set[str], own: tuple[str, ...] = ("lookingportrait.com",)) -> dict:
        """The numbers for the days in `dates`. A visitor = one mark on one day (the same person counts once a day).
        langs = the language folders of the web site besides English (/de/, /fr/ …)."""
        idx = {d: i for i, d in enumerate(dates)}
        n = len(dates)
        day_v = [set() for _ in range(n)]
        day_cn = [set() for _ in range(n)]
        views = [0] * n
        by: dict[str, dict[str, list]] = {"country": {}, "lang": {}, "page": {}, "source": {}}  # key -> [marks, views]
        start, total = None, set()
        for r in _read(self.path):
            start = r["t"] if start is None else start
            d = self.day_of(r["t"])
            i = idx.get(d)
            if i is None:
                continue
            v, c, p = (d, r.get("v")), r.get("c") or "", r.get("p") or "/"
            views[i] += 1
            day_v[i].add(v)
            if c == "CN":
                day_cn[i].add(v)
            first = p.split("/")[1] if p.count("/") > 1 else ""
            src = r.get("r") or ""
            src = "" if src in own or src.endswith(tuple("." + o for o in own)) else src
            for kind, key in (("country", c), ("lang", first if first in langs else "en"), ("page", p), ("source", src)):
                e = by[kind].setdefault(key, [set(), 0])
                if kind != "source" or v not in total:  # where from: only the first page of the visitor on that day
                    e[0].add(v)
                e[1] += 1
            total.add(v)

        def top(kind, limit):
            rows = sorted(((k, len(e[0]), e[1]) for k, e in by[kind].items() if e[0]), key=lambda x: (-x[1], -x[2], x[0]))
            return [{"key": k, "visitors": a, "views": b} for k, a, b in rows[:limit]]

        return {
            "start": start, "geo": self.geo.month or None,
            "series": {"visitors": [len(s) for s in day_v], "visitors_cn": [len(s) for s in day_cn],
                       "visitors_other": [len(a) - len(b) for a, b in zip(day_v, day_cn)], "views": views},
            "visitors": len(total), "views": sum(views), "today": len(day_v[-1]) if n else 0,
            "china": len(by["country"].get("CN", [()])[0]),
            "countries": top("country", 300), "langs": top("lang", 20), "pages": top("page", 30), "sources": top("source", 30),
        }


def _read(path: Path) -> list[dict]:
    out = []
    try:
        with open(path) as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(r, dict) and isinstance(r.get("t"), (int, float)):
                    out.append(r)
    except OSError:
        pass
    return out
