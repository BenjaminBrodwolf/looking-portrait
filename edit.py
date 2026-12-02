#!/usr/bin/env python3
"""
Editor for the exported portraits: tune the feel live, paint the region that may move, render again.

  python edit.py                # opens http://localhost:8765 with all heads in dist/
  python edit.py --port 9000 --dist dist --no-browser

Only reachable from this computer (127.0.0.1). Saving writes into dist/<name>/:
manifest.json (values), <name>-mask.png (region), and refreshes index.html / embed.html / standalone.html.
"""
import argparse
import json
import mimetypes
import re
import subprocess
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from lookingportrait.export import write_pages
from lookingportrait.paths import ROOT, WEB

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$")
PLAYER_KEYS = {"ease", "damping", "smooth", "reach", "range", "idle", "look-at", "morph", "fade-ms", "blink-every",
               "blink-ms", "blink-double", "smile-on", "smile-max", "smile-in", "smile-out"}
RENDER_KEYS = {"yaw", "pitch", "pitch_up", "eye_x", "eye_y", "smile", "grid", "size", "quality", "head"}
MAX_BODY = 60 * 1024 * 1024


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

    @classmethod
    def start(cls, name: str, manifest: Path, preview: bool):
        with cls.lock:
            if cls.proc and cls.proc.poll() is None:
                return False
            cmd = [sys.executable, "-u", str(ROOT / "generate.py"), "--from", str(manifest)]
            if preview:
                cmd.append("--preview")
            cls.name = name if name.endswith("-preview") or not preview else name + "-preview"
            cls.log, cls.exit, cls.progress, cls.eta = ["$ " + " ".join(cmd[1:])], None, 0.0, ""
            cls.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=cls._read, daemon=True).start()
        return True

    @classmethod
    def _read(cls):
        for line in cls.proc.stdout:
            line = line.rstrip()
            m = re.search(r"\[(\d+)/(\d+)\].*?~(\d+)s left", line)
            if m:
                cls.progress = int(m[1]) / int(m[2])
                s = int(m[3])
                cls.eta = f"noch ca. {s // 60} Min. {s % 60} s" if s >= 60 else f"noch ca. {s} s"
            if re.match(r"^[WIE]\d{4} ", line) or "warnings.warn" in line:
                continue  # MediaPipe / torch noise
            if "\r" not in line:
                cls.log.append(line)
                del cls.log[:-200]
        cls.exit = cls.proc.wait()
        cls.progress = 1.0 if cls.exit == 0 else cls.progress
        cls.done_at = time.time()

    @classmethod
    def status(cls):
        running = bool(cls.proc and cls.proc.poll() is None)
        return {"running": running, "name": cls.name, "exit": None if running else cls.exit, "progress": cls.progress,
                "eta": cls.eta, "log": "\n".join(cls.log[-60:]), "done_at": cls.done_at}


def make_handler(dist: Path):
    class H(BaseHTTPRequestHandler):
        server_version = "looking-portrait-editor"

        def log_message(self, fmt, *args):  # quiet
            pass

        # ---- helpers
        def send(self, code, body=b"", ctype="text/plain; charset=utf-8"):
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def json(self, obj, code=200):
            self.send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

        def body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("zu gross")
            return self.rfile.read(n)

        def same_origin(self) -> bool:
            # block other web pages from writing (they could post to localhost)
            origin = self.headers.get("Origin")
            return origin is None or urlparse(origin).netloc == self.headers.get("Host")

        def head_dir(self, name):
            if not NAME.match(name):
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
            self.send(200, p.read_bytes(), ctype)

        # ---- routes
        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            if path in ("/", "/editor", "/editor/"):
                self.send_response(302)
                self.send_header("Location", "/web/editor.html")
                self.end_headers()
            elif path.startswith("/web/"):
                self.file(WEB, path[5:])
            elif path.startswith("/dist/"):
                self.file(dist, path[6:])
            elif path == "/api/heads":
                names = sorted(p.parent.name for p in dist.glob("*/manifest.json") if NAME.match(p.parent.name))
                self.json(names)
            elif path == "/api/render":
                self.json(Job.status())
            else:
                self.send(404, "nicht gefunden")

        do_HEAD = do_GET

        def route(self):
            m = re.match(r"^/api/heads/([^/]+)/(manifest|mask|render)$", unquote(urlparse(self.path).path))
            if not m:
                return None, None, None
            d = self.head_dir(m[1])
            return m[1], m[2], d

        def do_POST(self):
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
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
                    man["alt"] = data["alt"]
                write_pages(d, man)
                return self.json(man)
            if what == "render":
                st = man.get("settings") or {}
                photo = Path(st.get("photo", ""))
                if not photo.is_file():
                    return self.send(409, f"Foto nicht gefunden: {photo}. Einmal von Hand rechnen: "
                                          f"python generate.py FOTO --from {man_path}")
                if not Job.start(name, man_path, bool(data.get("preview"))):
                    return self.send(409, "Es rechnet schon. Bitte warten.")
                return self.json(Job.status())
            self.send(405, "")

        def do_PUT(self):
            if not self.same_origin():
                return self.send(403, "nur von dieser Seite")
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
    p.add_argument("--dist", type=Path, default=ROOT / "dist", help="folder with the exports")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    a.dist.mkdir(exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.dist.resolve()))
    url = f"http://localhost:{a.port}/"
    print(f"Editor: {url}   (Ctrl+C zum Beenden)")
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
