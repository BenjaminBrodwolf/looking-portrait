#!/usr/bin/env python3
"""
Editor for the exported portraits: tune the feel live, paint the region that may move, render again,
add new photos, download the export as ZIP.

On your computer:
  python edit.py                # opens http://localhost:8765 with all heads in dist/

On a server (password protected, see Dockerfile.editor):
  EDITOR_PASSWORD=… python edit.py --host 0.0.0.0 --data /data --no-browser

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
from lookingportrait.export import write_pages
from lookingportrait.paths import ROOT, WEB
from lookingportrait import share

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")
PLAYER_KEYS = {"breathe", "ease", "damping", "smooth", "reach", "range", "idle", "look-at", "morph", "fade-ms", "blink-every",
               "blink-ms", "blink-double", "smile-on", "smile-max", "smile-in", "smile-out"}
RENDER_KEYS = {"yaw", "pitch", "pitch_up", "eye_x", "eye_y", "smile", "smile_open", "eyes", "grid", "size", "quality", "head"}
MAX_BODY = 60 * 1024 * 1024
PHOTO_TYPES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp"}
SESSION_DAYS = 30


class Job:
    """The one render that may run at a time."""
    lock = threading.Lock()
    proc = None
    name = None
    log: list[str] = []
    exit = None
    progress = None
    eta = ""
    done_at = None
    state: Path | None = None  # the running job is noted here, so a restart of the server continues it

    @classmethod
    def start(cls, name: str, args: list[str], work: Path, resumed: bool = False, script: str = "generate.py"):
        with cls.lock:
            if cls.proc and cls.proc.poll() is None:
                return False
            cmd = [sys.executable, "-u", str(ROOT / script), *args, "--work", str(work)]
            cls.name = name
            cls.log, cls.exit, cls.progress, cls.eta = [f"$ {Path(script).name} " + " ".join(args)], None, 0.0, ""
            if resumed:
                cls.log.append("(Server wurde neu gestartet: rechnet weiter, fertige Bilder bleiben.)")
            cls.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            if cls.state:
                cls.state.write_text(json.dumps({"name": name, "args": args, "work": str(work), "script": script}))
        threading.Thread(target=cls._read, daemon=True).start()
        threading.Thread(target=cls._beat, args=(cls.proc,), daemon=True).start()
        return True

    @classmethod
    def _beat(cls, proc):
        """While rendering, touch the note every 5 s: another server sees that this one is still at work."""
        while proc.poll() is None and cls.state:
            try:
                if cls.state.exists():
                    cls.state.touch()
            except OSError:
                pass
            time.sleep(5)

    @classmethod
    def resume(cls):
        """
        A render that was running when the server stopped (e.g. an update): start it again.
        During an update the old server may still run for a moment: wait until its note is quiet.
        """
        def run():
            while cls.state and cls.state.exists() and time.time() - cls.state.stat().st_mtime < 30:
                time.sleep(5)
            if not cls.state or not cls.state.exists():
                return
            try:
                j = json.loads(cls.state.read_text())
                if j.get("script", "").endswith("job.py") and "gpu" in j["args"]:
                    cls.state.unlink(missing_ok=True)  # a GPU job is not restarted: the pod was deleted
                    return
                cls.start(j["name"], j["args"], Path(j["work"]), resumed=True, script=j.get("script", "generate.py"))
            except (ValueError, KeyError, OSError):
                cls.state.unlink(missing_ok=True)
        threading.Thread(target=run, daemon=True).start()

    @classmethod
    def _read(cls):
        for line in cls.proc.stdout:
            line = line.rstrip()
            m = re.search(r"\[(\d+)/(\d+)\].*?~(\d+)s left", line)
            if m:
                cls.progress = int(m[1]) / int(m[2])
                s = int(m[3])
                cls.eta = f"noch ca. {s // 60} Min. {s % 60} s" if s >= 60 else f"noch ca. {s} s"
            if re.match(r"^[WIE]\d{4} ", line) or "warnings.warn" in line or line.startswith("INFO:"):
                continue  # MediaPipe / torch noise
            if "\r" not in line:
                cls.log.append(line)
                del cls.log[:-200]
        cls.exit = cls.proc.wait()
        cls.progress = 1.0 if cls.exit == 0 else cls.progress
        if cls.state and cls.exit == 0:
            cls.state.unlink(missing_ok=True)
        cls.done_at = time.time()

    @classmethod
    def stop(cls) -> bool:
        """Stop the render. Finished frames stay in work/, so the same render later goes on from there."""
        with cls.lock:
            if not cls.proc or cls.proc.poll() is not None:
                return False
            if cls.state:
                cls.state.unlink(missing_ok=True)  # no resume after a restart
            cls.proc.terminate()
            cls.log.append("(Abgebrochen.)")
            return True

    @classmethod
    def status(cls):
        running = bool(cls.proc and cls.proc.poll() is None)
        return {"running": running, "name": cls.name, "exit": None if running else cls.exit, "progress": cls.progress,
                "eta": cls.eta, "log": "\n".join(cls.log[-60:]), "done_at": cls.done_at}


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
<style>
:root{--bg:#f3f2ee;--panel:#fff;--ink:#1c1f1d;--muted:#646b67;--line:#dedcd5;--accent:#5b3fd1;--accent-ink:#fff;--bad:#a3261b}
@media (prefers-color-scheme:dark){:root{--bg:#141615;--panel:#1d201e;--ink:#eceeeb;--muted:#9ba29e;--line:#2f3431;--accent:#9d86ff;--accent-ink:#140d33;--bad:#ff8a7a}}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
body{display:grid;place-items:center;padding:16px}
form{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:28px;width:min(360px,100%);display:grid;gap:14px}
h1{margin:0;font-size:1.2rem}p{margin:0;color:var(--muted);font-size:.92rem}
input{font:inherit;padding:.65rem .75rem;border:1px solid var(--line);border-radius:9px;background:var(--bg);color:var(--ink)}
button{font:inherit;font-weight:650;padding:.7rem;border:0;border-radius:9px;background:var(--accent);color:var(--accent-ink);cursor:pointer}
.err{color:var(--bad)}
</style></head><body>
<form method="post" action="/login"><h1>Portrait-Editor</h1><p>Bitte Passwort eingeben.</p>
<input type="password" name="password" autocomplete="current-password" autofocus required aria-label="Passwort">
{msg}<button>Anmelden</button></form></body></html>"""


STARTED = time.time()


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
    dist, work, fotos = data / "dist", data / "work", data / "fotos"
    driver = DriverAPI(data)
    shares = share.Shares(data)

    class H(BaseHTTPRequestHandler):
        server_version = "looking-portrait-editor"

        def log_message(self, fmt, *args):  # quiet
            pass

        # ---- helpers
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

        def ip(self):
            return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

        def https(self):
            return self.headers.get("X-Forwarded-Proto") == "https"

        def same_origin(self) -> bool:
            # block other web pages from writing (they could post to this server)
            origin = self.headers.get("Origin")
            return origin is None or urlparse(origin).netloc == self.headers.get("Host")

        def allowed(self) -> bool:
            """Logged in? If not, answer (login page or 401) and return False."""
            if auth.valid(self.headers.get("Cookie")):
                return True
            if self.path.startswith("/api/") or self.command != "GET":
                self.send(401, "Bitte neu anmelden.")
            else:
                self.redirect("/login")
            return False

        def head_dir(self, name):
            if not NAME.match(name or ""):
                return None
            d = dist / name
            return d if (d / "manifest.json").is_file() else None

        def file(self, base: Path, rel: str):
            p = (base / rel).resolve()
            if base.resolve() not in p.parents or not p.is_file():
                return self.send(404, "nicht gefunden")
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            if p.suffix == ".webp":
                ctype = "image/webp"
            if ctype.startswith("video/"):  # videos: answer byte ranges, so the browser can seek, and never load them whole
                return self.video(p, ctype)
            self.send(200, p.read_bytes(), ctype)

        def video(self, p: Path, ctype: str):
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
                         ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin")):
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
            if path == "/login":
                return self.send(200, LOGIN.replace("{msg}", ""), "text/html; charset=utf-8") if auth.on else self.redirect("/")
            if path == "/logout":
                return self.redirect("/login", {"Set-Cookie": "lp_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
            if path.startswith("/p/") or path == "/anleitung":  # public demo links: no login
                return self.public(path)
            if not self.allowed():
                return
            if path in ("/", "/editor", "/editor/"):
                head = parse_qs(urlparse(self.path).query).get("head", [""])[0]
                self.redirect("/web/editor.html" + ("?head=" + head if NAME.match(head) else ""))
            elif driver.get(self, path):
                pass
            elif path.startswith("/web/"):
                self.file(WEB, path[5:])
            elif path.startswith("/dist/"):
                self.file(dist, path[6:])
            elif path == "/api/heads":
                names = sorted(p.parent.name for p in dist.glob("*/manifest.json") if NAME.match(p.parent.name))
                self.json(names)
            elif path == "/api/info":
                self.json({"auth": auth.on, "cpus": os.cpu_count(), **machine()})
            elif path == "/api/render":
                self.json(Job.status())
            elif (m := re.match(r"^/api/heads/([^/]+)/zip$", path)) and (d := self.head_dir(m[1])):
                t = shares.token(d)
                self.send(200, share.zip_export(d, m[1], t and self.share_url(t)), "application/zip",
                          {"Content-Disposition": f'attachment; filename="{m[1]}.zip"'})
            elif (m := re.match(r"^/api/heads/([^/]+)/share$", path)) and (d := self.head_dir(m[1])):
                t = shares.token(d)
                self.json({"url": t and self.share_url(t)})
            else:
                self.send(404, "nicht gefunden")

        def do_HEAD(self):
            self.do_GET()

        def share_url(self, token):
            host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "localhost"
            return f"{'https' if self.https() else 'http'}://{host}/p/{token}/"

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
            cors = {"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=300", "frame_ok": True}
            if f == "":
                return self.send(200, share.demo_page(man, m[1], self.share_url(m[1])), "text/html; charset=utf-8",
                                 {"Cache-Control": "no-cache", "frame_ok": True})
            if f == "manifest.json":
                return self.send(200, json.dumps(share.public_manifest(man), ensure_ascii=False),
                                 "application/json; charset=utf-8", cors)
            if f == "looking-portrait.js":  # always the newest script
                return self.send(200, (WEB / "looking-portrait.js").read_bytes(), "text/javascript; charset=utf-8", cors)
            if f == f"{d.name}.zip":
                return self.send(200, share.zip_export(d, d.name, self.share_url(m[1])), "application/zip",
                                 {"Content-Disposition": f'attachment; filename="{d.name}.zip"'})
            if f == "vorschau.jpg":
                return self.send(200, share.preview_image(d, man), "image/jpeg", cors)
            if f in share.public_files(man) and (d / f).is_file():
                return self.send(200, (d / f).read_bytes(), "image/webp", cors)
            self.send(404, "nicht gefunden")

        def route(self):
            m = re.match(r"^/api/heads/([^/]+)/(manifest|mask|render)$", unquote(urlparse(self.path).path))
            if not m:
                return None, None, None
            return m[1], m[2], self.head_dir(m[1])

        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/login" and auth.on:
                try:
                    pw = parse_qs(self.body().decode(errors="replace")).get("password", [""])[0]
                except ValueError:
                    pw = ""
                ok = auth.check(self.ip(), pw)
                if ok:
                    cookie = (f"lp_session={auth.token()}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict"
                              + ("; Secure" if self.https() else ""))
                    return self.redirect("/", {"Set-Cookie": cookie})
                msg = "Zu viele Versuche. Bitte 10 Minuten warten." if ok is None else "Falsches Passwort."
                return self.send(401 if ok is False else 429, LOGIN.replace("{msg}", f'<p class="err">{msg}</p>'),
                                 "text/html; charset=utf-8")
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
            if not self.allowed():
                return
            if path == "/api/heads":
                return self.new_head()
            if path == "/api/render/stop":
                return self.json({"stopped": Job.stop()})
            if driver.post(self, path, Job):
                return
            if (m := re.match(r"^/api/heads/([^/]+)/share$", path)) and (d := self.head_dir(m[1])):
                return self.json({"url": self.share_url(shares.create(d))})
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
                player = {k: v for k, v in (data.get("player") or {}).items() if k in PLAYER_KEYS}
                nxt = {k: v for k, v in (data.get("next_render") or {}).items() if k in RENDER_KEYS}
                if player:
                    man["player"] = player
                if nxt:
                    man["next_render"] = nxt
                if isinstance(data.get("alt"), str):
                    man["alt"] = data["alt"][:300]
                write_pages(d, man)
                return self.json(man)
            if what == "render":
                st = man.get("settings") or {}
                photo = Path(st.get("photo", ""))
                if not photo.is_file():
                    return self.send(409, f"Foto nicht gefunden: {photo.name}. Bitte das Foto mit «Neuer Kopf» "
                                          f"nochmal hochladen, mit dem gleichen Namen.")
                preview = bool(data.get("preview"))
                job = name if name.endswith("-preview") or not preview else name + "-preview"
                args = ["--from", str(man_path)] + (["--preview"] if preview else [])
                if not Job.start(job, args, work):
                    return self.send(409, "Es rechnet schon. Bitte warten.")
                return self.json(Job.status())
            self.send(405, "")

        def new_head(self):
            """A new photo: body = the image, query = name, alt, full=1, preview=1."""
            q = parse_qs(urlparse(self.path).query)
            name = re.sub(r"[^a-z0-9-]+", "-", (q.get("name", [""])[0]).lower()).strip("-")[:60]
            if not NAME.match(name):
                return self.send(400, "Name fehlt: nur Buchstaben, Zahlen und - erlaubt.")
            try:
                img = self.body()
            except ValueError:
                return self.send(413, "Foto zu gross (max. 60 MB).")
            ext = next((e for sig, e in PHOTO_TYPES.items() if img.startswith(sig)), None)
            if not ext or (ext == ".webp" and img[8:12] != b"WEBP"):
                return self.send(400, "Bitte ein JPG, PNG oder WebP hochladen.")
            fotos.mkdir(parents=True, exist_ok=True)
            for old in fotos.glob(name + ".*"):
                old.unlink()
            photo = fotos / (name + ext)
            photo.write_bytes(img)
            args = [str(photo), "--name", name, "--out", str(dist), "--alt", q.get("alt", [""])[0][:300]]
            if q.get("full", ["1"])[0] == "1":
                args.append("--full")
            if q.get("preview", ["0"])[0] == "1":
                args.append("--preview")
            job = name + ("-preview" if "--preview" in args else "")
            if not Job.start(job, args, work):
                return self.send(409, "Es rechnet schon. Bitte warten.")
            return self.json(Job.status())

        def do_PUT(self):
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
            if not self.allowed():
                return
            if urlparse(self.path).path == "/api/driver/mask":
                return driver.mask(self, "PUT")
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
            if urlparse(self.path).path == "/api/driver/mask":
                return driver.mask(self, "DELETE")
            if (m := re.match(r"^/api/heads/([^/]+)/share$", urlparse(self.path).path)) and (d := self.head_dir(m[1])):
                return self.json({"removed": shares.remove(d)})
            name, what, d = self.route()
            if not d or what != "mask":
                return self.send(404, "")
            man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            if man.pop("mask", None):
                (d / f"{name}-mask.png").unlink(missing_ok=True)
            write_pages(d, man)
            self.json(man)

    return H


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
    Job.state = data / ".render-job.json"
    Job.resume()
    threading.Thread(target=gpu.sweep, daemon=True).start()  # delete GPU pods left over from a crash
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(data, auth))
    url = f"http://localhost:{a.port}/"
    print(f"Editor: {url}  Daten: {data}  Passwort: {'ja' if auth.on else 'nein'}   (Ctrl+C zum Beenden)", flush=True)
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
