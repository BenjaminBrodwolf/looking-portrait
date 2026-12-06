"""Render on a rented RunPod GPU.

Needs env RUNPOD_API_KEY. A pod is billed per second while it exists (RTX 4090 about 0.35-0.70 USD/h), also while it starts.

Two ways:
- The editor (edit.py) keeps a small pool (class Pool): jobs wait for one GPU, the GPU stays on while jobs are waiting and a
  few minutes after the last one (a next job then starts at once), then it is deleted. It hands the pod to the job script
  in env LP_GPU_POD; the script then neither creates nor deletes a pod.
- Without LP_GPU_POD (command line), render() makes its own pod and ALWAYS deletes it at the end.
"""
import io
import json
import os
import re
import secrets
import tarfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.runpod.io/v2"
IMAGE = "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04"
GPUS = ["NVIDIA GeForce RTX 4090", "NVIDIA RTX A5000", "NVIDIA GeForce RTX 3090", "NVIDIA L4", "NVIDIA RTX A4000"]
PREFIX = "lp7x7-"
REPO = "https://github.com/BenjaminBrodwolf/looking-portrait"
RESULT_EXT = (".png", ".jpg", ".npy", ".json")


def available() -> bool:
    return bool(os.environ.get("RUNPOD_API_KEY"))


def rest(method: str, path: str, body=None) -> dict:
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "Authorization": "Bearer " + os.environ["RUNPOD_API_KEY"],
                                          "User-Agent": "looking-portrait-editor"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"RunPod {e.code}: {e.read()[:300].decode(errors='replace')}") from None
    return json.loads(raw) if raw.strip() else {}


def create_pod(token: str, ref: str, log) -> dict:
    """Rent one GPU. Returns {"id", "gpu", "cost_hr"}. The pod clones the repo and starts driver7x7/gpu_worker.py."""
    start = ("(command -v git >/dev/null || (apt-get update -qq && apt-get install -y -qq git >/dev/null 2>&1)); "
             f"git clone -q --depth 1 -b {ref} {REPO} /lp && cd /lp && python -u driver7x7/gpu_worker.py")
    last = None
    for gpu in GPUS:
        for cloud in ("SECURE", "COMMUNITY"):
            try:
                pod = rest("POST", "/pods", {
                    "name": PREFIX + time.strftime("%Y%m%d-%H%M%S"), "image": IMAGE, "cloud": cloud,
                    "args": "bash -c " + json.dumps(start), "disk": 25, "ports": ["8000/http"],
                    "env": {"LP_TOKEN": token}, "startSsh": False,
                    "gpu": {"id": gpu, "count": 1, "minVcpuCountPerGpu": 4, "minRamPerGpu": 16}})
                if pod.get("id"):
                    cost = pod.get("costPerHr") or pod.get("adjustedCostPerHr") or pod.get("cost")
                    log(f"GPU gemietet: {gpu} ({cloud.lower()})" + (f", {cost} USD/h" if cost else ""))
                    return {"id": pod["id"], "gpu": gpu.replace("NVIDIA ", "").replace("GeForce ", ""),
                            "cost_hr": float(cost) if cost else None}
            except (RuntimeError, urllib.error.URLError) as e:
                last = e
    raise RuntimeError(f"Keine GPU frei bei RunPod ({last}). Später nochmals oder hier rechnen.")


def delete_pod(pod_id: str, log=print) -> bool:
    for _ in range(5):
        try:
            rest("DELETE", f"/pods/{pod_id}")
            log("GPU wieder gelöscht (kostet nichts mehr).")
            return True
        except Exception as e:  # noqa: BLE001
            if "404" in str(e):
                return True
            log(f"Löschen fehlgeschlagen, nochmals: {e}")
            time.sleep(5)
    return False


def sweep(max_age_s=3600, log=print, keep=()):
    """Delete leftover pods of this tool (e.g. the editor crashed while a pod ran)."""
    if not available():
        return
    try:
        pods = rest("GET", "/pods")
        pods = pods if isinstance(pods, list) else pods.get("pods") or []
    except Exception as e:  # noqa: BLE001
        log(f"RunPod-Liste nicht lesbar: {e}")
        return
    for p in pods:
        if not (p.get("name") or "").startswith(PREFIX) or p.get("id") in keep:
            continue
        try:
            age = time.time() - time.mktime(time.strptime(p["name"][len(PREFIX):], "%Y%m%d-%H%M%S"))
        except ValueError:
            age = max_age_s + 1
        if age > max_age_s:
            log(f"Alte GPU {p['id']} gefunden, wird gelöscht.")
            delete_pod(p["id"], log)


def call(url, token, method="GET", data=None, timeout=60):
    req = urllib.request.Request(url, data=data, method=method, headers={
        "X-LP-Token": token, "Content-Type": "application/octet-stream", "User-Agent": "looking-portrait-editor"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def retry(fn, tries=6):
    """The RunPod proxy sometimes answers 404/502 for a few seconds, even when the pod is up."""
    for i in range(tries):
        try:
            return fn()
        except urllib.error.HTTPError as e:
            if e.code not in (404, 502, 503, 504) or i == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
        time.sleep(3 + 2 * i)


def pod_url(pod_id: str) -> str:
    return f"https://{pod_id}-8000.proxy.runpod.net"


# ---------------------------------------------------------------- pool (lives in edit.py)

class Pool:
    """
    The editor's GPUs. acquire() gives a free warm pod or rents a new one (at most `max_pods` at a time; the caller
    queues when none is free). release() keeps a pod warm for `keep_s` seconds after a good job, so the next GPU job
    starts at once. A reaper thread deletes pods whose warm time is over. Pod ids are noted in `note`, so pods of a
    crashed or updated editor are deleted at the next start.
    """

    def __init__(self, note: Path | None = None, keep_s: int = 300, max_pods: int = 1, log=print):
        self.note, self.keep_s, self.max_pods, self.log = note, keep_s, max_pods, log
        self.lock = threading.RLock()
        self.pods: dict[str, dict] = {}
        self.spent = 0.0  # USD of deleted pods since the editor started
        self.ref = os.environ.get("LP_GPU_REF", "main")

    def start(self):
        """Delete pods of an earlier editor run, then watch warm pods."""
        if self.note and self.note.exists():
            try:
                old = json.loads(self.note.read_text())
            except ValueError:
                old = []
            for pid in old:
                self.log(f"GPU {pid} vom letzten Server-Start: wird gelöscht.")
                delete_pod(pid, self.log)
            self.note.unlink(missing_ok=True)
        threading.Thread(target=self._reaper, daemon=True).start()

    def _save(self):
        if self.note:
            try:
                self.note.write_text(json.dumps(list(self.pods)))
            except OSError:
                pass

    def free_slots(self) -> bool:
        """Can a GPU job start now (a warm pod is idle, or a new pod may be rented)?"""
        with self.lock:
            return any(p["state"] == "idle" for p in self.pods.values()) or len(self.pods) < self.max_pods

    def acquire(self, log) -> dict:
        with self.lock:
            for p in self.pods.values():
                if p["state"] == "idle":
                    p["state"], p["idle_until"] = "busy", None
                    log(f"GPU ist schon an ({p['gpu']}): kein neuer Start nötig.")
                    return p
            token = secrets.token_hex(24)
            info = create_pod(token, self.ref, log)
            p = {**info, "token": token, "url": pod_url(info["id"]), "created": time.time(), "state": "busy",
                 "idle_until": None, "jobs": 0}
            self.pods[p["id"]] = p
            self._save()
            return p

    def release(self, pod: dict, ok: bool):
        with self.lock:
            p = self.pods.get(pod["id"])
            if not p:
                return
            p["jobs"] += 1
            if ok and self.keep_s > 0:
                p["state"], p["idle_until"] = "idle", time.time() + self.keep_s
                self.log(f"GPU bleibt noch {self.keep_s // 60} Min. an, falls gleich noch eine Rechnung kommt.")
                return
        self._delete(pod["id"])

    def _delete(self, pid: str):
        with self.lock:
            p = self.pods.pop(pid, None)
            self._save()
        if p:
            delete_pod(pid, self.log)
            self.spent += self.cost(p)

    def shutdown_idle(self):
        """Delete all warm pods now («GPU jetzt ausschalten»)."""
        for pid, p in list(self.pods.items()):
            if p["state"] == "idle":
                self._delete(pid)

    def _reaper(self):
        while True:
            time.sleep(10)
            now = time.time()
            for pid, p in list(self.pods.items()):
                if p["state"] == "idle" and p["idle_until"] and p["idle_until"] < now:
                    self._delete(pid)

    @staticmethod
    def cost(p) -> float:
        return (time.time() - p["created"]) / 3600 * (p.get("cost_hr") or 0.69)

    def status(self) -> dict:
        now = time.time()
        with self.lock:
            pods = [{"id": p["id"], "gpu": p["gpu"], "state": p["state"], "since_s": int(now - p["created"]),
                     "idle_left_s": int(p["idle_until"] - now) if p["idle_until"] else None, "jobs": p["jobs"],
                     "cost_hr": p.get("cost_hr"), "cost_usd": round(self.cost(p), 3)} for p in self.pods.values()]
        return {"available": available(), "pods": pods, "keep_s": self.keep_s, "max_pods": self.max_pods,
                "spent_usd": round(self.spent + sum(p["cost_usd"] for p in pods), 3)}


# ---------------------------------------------------------------- one job on a pod (runs in the job script)

def given_pod():
    """The pod the editor handed to this job script (env LP_GPU_POD), or None."""
    try:
        p = json.loads(os.environ.get("LP_GPU_POD") or "null")
        return p if p and p.get("id") and p.get("token") else None
    except ValueError:
        return None


def run_job(tar: bytes, body: dict, dst: Path, progress, log, ref: str = "main", setup_timeout=1200, run_timeout=1800) -> dict:
    """
    Send the job (tar of input files + run body) to a pod, wait, fetch the result files into dst.
    Uses the pod from env LP_GPU_POD (the editor's pool) or rents its own and deletes it afterwards.
    Returns the pod's last health answer.
    """
    pod = given_pod()
    own = pod is None
    if own:
        token = secrets.token_hex(24)
        pod = {**create_pod(token, ref, log), "token": token}
    url, token = pod.get("url") or pod_url(pod["id"]), pod["token"]
    try:
        t0, state, shown = time.time(), "", set()
        while True:
            if time.time() - t0 > setup_timeout:
                raise RuntimeError("GPU wurde nicht rechtzeitig bereit.")
            try:
                h = json.loads(call(url + "/health", token, timeout=20))
                if h["state"] != state:
                    state = h["state"]
                    if state == "setup":
                        log("GPU startet und lädt das Modell (meist ca. 1 Minute, manchmal bis 4) …")
                    elif state == "ready" and time.time() - t0 > 5:
                        log("GPU: bereit")
                for line in h["log"].splitlines():  # how long each setup part took (for the log)
                    if line[9:].startswith("setup ") and line not in shown:
                        shown.add(line)
                        log("GPU " + line[9:])
                if h["state"] == "ready" or (h.get("setup_ok") and h["state"] in ("done", "error")):
                    break
                if h["state"] == "error":
                    raise RuntimeError("Einrichten auf der GPU fehlgeschlagen:\n" + h["log"][-1500:])
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
                pass  # pod still starting, proxy answers 404/502
            progress(min(0.9, (time.time() - t0) / 240), "GPU startet")
            time.sleep(5)
        if time.time() - t0 > 10:
            log(f"GPU bereit nach {time.time() - t0:.0f} s.")
        retry(lambda: call(url + "/input.tar", token, "PUT", tar, timeout=300))
        try:
            retry(lambda: call(url + "/run", token, "POST", json.dumps(body).encode()))
        except urllib.error.HTTPError as e:
            if e.code != 409:  # 409 = it runs already (an earlier try got through)
                raise
        t1, seen = time.time(), 0
        while True:
            if time.time() - t1 > run_timeout:
                raise RuntimeError("GPU-Rechnung dauert zu lange.")
            time.sleep(3)
            try:
                h = json.loads(call(url + "/health", token, timeout=20))
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
                continue
            for line in h["log"].splitlines():
                m = re.search(r"progress (\d+)/(\d+)", line) or re.search(r"\[(\d+)/(\d+)\]", line)
                if m and int(m[1]) > seen and int(m[2]) > 0:
                    seen = int(m[1])
                    progress(int(m[1]) / int(m[2]), "GPU rechnet")
            if h["state"] == "done":
                break
            if h["state"] == "error":
                raise RuntimeError("Fehler auf der GPU:\n" + h["log"][-1500:])
        dst.mkdir(parents=True, exist_ok=True)
        got = 0
        while True:  # in parts of 40 files: one large download can break at the proxy
            data = None
            for attempt in range(4):
                try:
                    data = call(url + f"/result.tar?offset={got}&count=40", token, timeout=300)
                    break
                except (urllib.error.URLError, TimeoutError, ConnectionError):
                    time.sleep(3 * (attempt + 1))
            if data is None:
                raise RuntimeError("Ergebnis liess sich nicht von der GPU laden.")
            k = 0
            with tarfile.open(fileobj=io.BytesIO(data)) as t:
                for m in t.getmembers():
                    if m.isfile() and "/" not in m.name and m.name.endswith(RESULT_EXT):
                        (dst / m.name).write_bytes(t.extractfile(m).read())
                        k += 1
            got += k
            if k < 40:
                break
        log(f"GPU fertig: {time.time() - t1:.0f} s gerechnet, {time.time() - t0:.0f} s mit Warten auf die GPU.")
        return h
    finally:
        if own:
            delete_pod(pod["id"], log)


def render(job_dir: Path, grid: int, photo: Path, args: list[str], dst: Path, progress, log,
           ref: str = "main", setup_timeout=1200, run_timeout=1800, kind: str = "grid"):
    """
    The reference-video jobs (driver7x7/job.py and video_job.py).
    kind "grid": job_dir holds selection_<grid>.json and driver_sel_<grid>/ from analyse_driver.py.
    kind "video": job_dir holds vcrops/ and meta.json from animate.py --prepare (grid is not used).
    """
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        t.add(photo, "photo" + photo.suffix.lower())
        if kind == "video":
            t.add(job_dir / "meta.json", "meta.json")
            t.add(job_dir / "vcrops", "vcrops")
            run_timeout = max(run_timeout, 3600)
        else:
            t.add(job_dir / f"selection_{grid}.json", f"selection_{grid}.json")
            t.add(job_dir / f"driver_sel_{grid}", f"driver_sel_{grid}")
        if "--region" in args:
            i = args.index("--region")
            t.add(args[i + 1], "mask.png")
            args = args[:i] + ["--region", "/job/mask.png"] + args[i + 2:]
    run_job(buf.getvalue(), {"args": args, "kind": kind}, dst, progress, log, ref, setup_timeout, run_timeout)
