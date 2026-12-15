#!/usr/bin/env python3
"""Runs inside a RunPod GPU pod (started by driver7x7/gpu.py). Standard library only at start.

On start it installs what the repo needs (system libs, Python packages, LivePortrait + weights, MediaPipe model), the
parts in parallel, and answers on port 8000:
  GET  /health        -> {"state": "setup"|"ready"|"running"|"done"|"error", "setup_ok": bool, "out_name": ..., "log": "..."}
  PUT  /input.tar     -> job files (photo, …); clears the files of an earlier job on this pod
  POST /run           -> {"args": [...], "kind": "grid"|"video"|"generate"}
  GET  /result.tar?offset=0&count=40  -> the result files, in parts
One pod can run many jobs one after another (the editor keeps it warm between jobs).
Every request needs the header X-LP-Token = env LP_TOKEN (the pod's URL is public).
The editor deletes the pod; this script never sees the RunPod key.
"""
import io
import json
import os
import re
import shutil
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
S = {"state": "setup", "setup_ok": False, "log": [], "out": None, "out_name": None}
T0 = time.time()
RESULT_EXT = (".png", ".jpg", ".npy", ".json")


def log(line):
    S["log"].append(time.strftime("%H:%M:%S ") + line.rstrip())
    del S["log"][:-80]


def run(cmd, cwd=ROOT, env=None):
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                         env={**os.environ, **(env or {})})
    for line in p.stdout:
        if line.strip() and not line.startswith(("W0000", "I0000")):
            log(line)
    return p.wait()


def step(name, cmd):
    t = time.time()
    rc = run(["bash", "-c", cmd])
    log(f"setup {name}: {'ok' if rc == 0 else f'exit {rc}'} in {time.time() - t:.0f} s")
    return rc


def setup():
    """Same as setup.sh, but the slow parts run at the same time (shorter start = less paid waiting)."""
    lp_commit = re.search(r"LP_COMMIT=(\w+)", (ROOT / "setup.sh").read_text())[1]
    py = sys.executable
    parts = {
        "system": "test -e /usr/lib/x86_64-linux-gnu/libGL.so.1 && test -e /usr/lib/x86_64-linux-gnu/libglib-2.0.so.0 || "
                  "(apt-get update -qq && apt-get install -y -qq --no-install-recommends libgl1 libglib2.0-0 >/dev/null)",
        "python": f"{py} -m pip install -q --disable-pip-version-check -r requirements.txt",
        "models": "mkdir -p vendor && "
                  "(test -d vendor/LivePortrait/src || (git clone -q https://github.com/KwaiVGI/LivePortrait.git vendor/LivePortrait"
                  f" && git -C vendor/LivePortrait checkout -q {lp_commit})) && "
                  "(test -f vendor/face_landmarker.task || curl -fsSL -o vendor/face_landmarker.task "
                  "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) && "
                  f"{py} -m pip install -q --disable-pip-version-check --target /tmp/hf huggingface_hub hf_transfer && "
                  f"PYTHONPATH=/tmp/hf HF_HUB_ENABLE_HF_TRANSFER=1 {py} -c \"from huggingface_hub import snapshot_download as d; "
                  "d('KwaiVGI/LivePortrait', local_dir='vendor/LivePortrait/pretrained_weights', "
                  "allow_patterns=['liveportrait/base_models/*', 'liveportrait/retargeting_models/*'])\"",
    }
    rcs = {}
    threads = [threading.Thread(target=lambda k=k, c=c: rcs.__setitem__(k, step(k, c))) for k, c in parts.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if any(rcs.values()):
        S["state"] = "error"
        log(f"setup failed: {rcs}")
        return
    try:
        import torch
        log(f"torch {torch.__version__}, cuda {torch.cuda.is_available()}")
        from importlib.metadata import version
        log("setup versions: " + ", ".join(f"{p} {version(p)}" for p in ("mediapipe", "opencv-python", "numpy", "scipy", "scikit-image")))
    except Exception as e:  # noqa: BLE001
        log(f"torch: {e}")
    log(f"setup ready after {time.time() - T0:.0f} s (since the worker started)")
    S["setup_ok"] = True
    S["state"] = "ready"


def run_parts(cmd, n=None):
    """
    generate.py does much of each pose on the CPU (flow, face points). One process leaves most CPU cores and the GPU
    idle, so run several processes (--part k/N), each on its share of the poses. Progress = finished poses.
    """
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 4)
    cores = min(cores, 16)  # a pod often sees all cores of the host, but gets only its share (e.g. 12)
    n = n or max(1, min(4, cores // 3))
    threads = max(1, cores // n)
    log(f"{n} processes, {threads} threads each ({os.cpu_count()} CPU cores seen)")
    procs = []
    for k in range(n):
        p = subprocess.Popen([*cmd, "--part", f"{k}/{n}"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1, env={**os.environ, "OMP_NUM_THREADS": str(threads)})
        procs.append(p)

        def read(p=p, k=k):
            for line in p.stdout:
                if line.strip() and not line.startswith(("W0000", "I0000")) and not re.match(r"^\s*\[\d+/\d+\]", line) \
                        and (k == 0 or "rror" in line or "Traceback" in line):
                    log(line)
        threading.Thread(target=read, daemon=True).start()
    last = None
    while any(p.poll() is None for p in procs):
        time.sleep(2)
        try:
            d = next(x for x in (JOB / "work").iterdir() if x.is_dir())
            total = json.loads((d / "settings.json").read_text())["grid"] ** 2
            per = {}  # finished frames per kind ("" = the open frame; x-<name> = an expression)
            for f in d.iterdir():
                if m := re.match(r"^(?:(.+)_)?\d+_\d+\.png$", f.name):
                    per[m[1] or ""] = per.get(m[1] or "", 0) + 1
            done = per[""] if "" in per else min(per.values(), default=0)  # only expressions: no open frames
            if (done, total) != last:
                last = (done, total)
                log(f"progress {done}/{total}")
        except (StopIteration, OSError, ValueError, KeyError):
            pass
    rcs = [p.wait() for p in procs]
    return next((rc for rc in rcs if rc), 0)


def render(args, kind="grid", parts=None):
    S["state"], S["out"], S["out_name"] = "running", None, None
    if kind == "generate":  # the normal editor: generate.py, frames are fetched from /job/work/<name>/
        cmd = [sys.executable, "-u", "generate.py", *args, "--device", "cuda", "--work", str(JOB / "work"),
               "--out", str(JOB / "out")]
    else:
        photo = next(p for p in JOB.iterdir() if p.name.startswith("photo."))
        if kind == "video":
            cmd = [sys.executable, "-u", "driver7x7/animate.py", str(photo), "--out", str(JOB),
                   "--device", "cuda", "--dst", "gpu_out", *args]
        else:
            sel = next(JOB.glob("selection_*.json"))
            grid = sel.stem.split("_")[1]
            cmd = [sys.executable, "-u", "driver7x7/render_driver.py", str(photo), "--grid", grid, "--out", str(JOB),
                   "--device", "cuda", "--dst", "gpu_out", *args]
    t = time.time()
    if kind == "generate":
        rc = run_parts(cmd, parts)
        if rc and parts != 1 and any("CUDA error" in line for line in S["log"][-60:]):
            # some GPU hosts do not like several processes on one GPU: go on in one process (finished frames stay)
            log("several processes failed on this GPU: going on with one")
            rc = run_parts(cmd, 1)
    else:
        rc = run(cmd)
    log(f"job exit {rc} in {time.time() - t:.0f} s")
    if kind == "generate":
        dirs = [d for d in (JOB / "work").iterdir() if d.is_dir()] if (JOB / "work").is_dir() else []
        S["out"] = dirs[0] if len(dirs) == 1 else None
        S["out_name"] = S["out"].name if S["out"] else None
        if rc == 0 and not S["out"]:
            log("no frame folder found")
            rc = 1
    else:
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
            return self.reply(200, {"state": S["state"], "setup_ok": S["setup_ok"], "out_name": S["out_name"],
                                    "log": "\n".join(S["log"][-30:])})
        if self.path.split("?")[0] == "/result.tar" and S["state"] == "done" and S["out"]:
            q = dict(p.split("=", 1) for p in self.path.partition("?")[2].split("&") if "=" in p)
            files = sorted(f for f in S["out"].iterdir() if f.is_file() and f.name.endswith(RESULT_EXT))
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
        if S["state"] == "running":
            return self.reply(409, {"state": S["state"]})
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            for m in t.getmembers():  # only plain files inside /job
                if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in Path(m.name).parts:
                    return self.reply(400, b"{}")
            shutil.rmtree(JOB, ignore_errors=True)  # a new job: forget the last one (files and log)
            S["log"] = [line for line in S["log"] if line[9:].startswith("setup")]
            JOB.mkdir()
            t.extractall(JOB)
        if S["setup_ok"]:
            S["state"], S["out"], S["out_name"] = "ready", None, None
        self.reply(200, {"files": len(list(JOB.rglob("*")))})

    def do_POST(self):
        if not self.ok():
            return
        if self.path == "/run" and S["state"] == "ready":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            args = [str(a) for a in body.get("args", [])]
            kind = body.get("kind") if body.get("kind") in ("video", "generate") else "grid"
            parts = int(body["parts"]) if str(body.get("parts", "")).isdigit() else None
            threading.Thread(target=render, args=(args, kind, parts), daemon=True).start()
            return self.reply(200, {"state": "running"})
        self.reply(409, {"state": S["state"]})


if __name__ == "__main__":
    threading.Thread(target=setup, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
