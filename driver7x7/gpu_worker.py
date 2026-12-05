#!/usr/bin/env python3
"""Runs inside a short-lived RunPod GPU pod (started by driver7x7/gpu.py). Standard library only at start.

On start it installs the repo's requirements and models (setup.sh) in the background and answers on port 8000:
  GET  /health        -> {"state": "setup"|"ready"|"running"|"done"|"error", "log": "..."}
  PUT  /input.tar     -> job files (photo, selection_<g>.json, driver_sel_<g>/, optional mask)
  POST /run           -> {"args": [...], "kind": "grid"|"video"} extra arguments for render_driver.py / animate.py
  GET  /result.tar?offset=0&count=40  -> the rendered frames (PNG or JPG), in parts
Every request needs the header X-LP-Token = env LP_TOKEN (the pod's URL is public).
The pod is deleted by the editor when the job ends; this script never sees the RunPod key.
"""
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOB = Path("/job")
TOKEN = os.environ.get("LP_TOKEN", "")
S = {"state": "setup", "log": [], "out": None}


def log(line):
    S["log"].append(time.strftime("%H:%M:%S ") + line.rstrip())
    del S["log"][:-80]


def run(cmd, cwd=ROOT):
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout:
        if line.strip() and not line.startswith(("W0000", "I0000")):
            log(line)
    return p.wait()


def setup():
    rc = run(["bash", "setup.sh"])
    if rc:
        S["state"] = "error"
        log(f"setup.sh exit {rc}")
        return
    try:
        import torch
        log(f"torch {torch.__version__}, cuda {torch.cuda.is_available()}")
    except Exception as e:  # noqa: BLE001
        log(f"torch: {e}")
    S["state"] = "ready"


def render(args, kind="grid"):
    S["state"] = "running"
    photo = next(p for p in JOB.iterdir() if p.name.startswith("photo."))
    if kind == "video":
        cmd = [sys.executable, "-u", "driver7x7/animate.py", str(photo), "--out", str(JOB),
               "--device", "cuda", "--dst", "gpu_out", *args]
    else:
        sel = next(JOB.glob("selection_*.json"))
        grid = sel.stem.split("_")[1]
        cmd = [sys.executable, "-u", "driver7x7/render_driver.py", str(photo), "--grid", grid, "--out", str(JOB),
               "--device", "cuda", "--dst", "gpu_out", *args]
    rc = run(cmd)
    S["out"] = JOB / "gpu_out"
    S["state"] = "done" if rc == 0 else "error"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def ok(self):
        if TOKEN and self.headers.get("X-LP-Token") == TOKEN:
            return True
        self.reply(403, b"{}")
        return False

    def do_GET(self):
        if not self.ok():
            return
        if self.path == "/health":
            return self.reply(200, {"state": S["state"], "log": "\n".join(S["log"][-30:])})
        if self.path.split("?")[0] == "/result.tar" and S["state"] == "done":
            q = dict(p.split("=", 1) for p in self.path.partition("?")[2].split("&") if "=" in p)
            files = sorted([*S["out"].glob("*.png"), *S["out"].glob("*.jpg")])
            if "offset" in q:
                files = files[int(q["offset"]):int(q["offset"]) + int(q.get("count", 40))]
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as t:
                for f in files:
                    t.add(f, f.name)
            return self.reply(200, buf.getvalue(), "application/x-tar")
        self.reply(404, b"{}")

    def do_PUT(self):
        if not self.ok():
            return
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        JOB.mkdir(exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            for m in t.getmembers():  # only plain files inside /job
                if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in Path(m.name).parts:
                    return self.reply(400, b"{}")
            t.extractall(JOB)
        self.reply(200, {"files": len(list(JOB.rglob("*")))})

    def do_POST(self):
        if not self.ok():
            return
        if self.path == "/run" and S["state"] == "ready":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            args = [str(a) for a in body.get("args", [])]
            kind = "video" if body.get("kind") == "video" else "grid"
            threading.Thread(target=render, args=(args, kind), daemon=True).start()
            return self.reply(200, {"state": "running"})
        self.reply(409, {"state": S["state"]})


if __name__ == "__main__":
    threading.Thread(target=setup, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
