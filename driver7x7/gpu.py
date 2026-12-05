"""Render on a rented RunPod GPU: start a pod, send the job, fetch the frames, ALWAYS delete the pod.

Needs env RUNPOD_API_KEY. Cost: the pod is billed per second while it exists (RTX 4090 ~0.35-0.70 USD/h);
one run of 49 frames is about 4-8 minutes including setup -> roughly 0.03-0.10 USD.
"""
import io
import json
import os
import secrets
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.runpod.io/v2"
IMAGE = "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04"
GPUS = ["NVIDIA GeForce RTX 4090", "NVIDIA RTX A5000", "NVIDIA GeForce RTX 3090", "NVIDIA L4", "NVIDIA RTX A4000"]
PREFIX = "lp7x7-"
REPO = "https://github.com/BenjaminBrodwolf/looking-portrait"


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


def create_pod(token: str, ref: str, log) -> str:
    start = ("apt-get update -qq && apt-get install -y -qq libgl1 libglib2.0-0 git >/dev/null 2>&1; "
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
                    log(f"GPU gemietet: {gpu} ({cloud.lower()})" + (f", {pod['costPerHr']} USD/h" if pod.get("costPerHr") else ""))
                    return pod["id"]
            except (RuntimeError, urllib.error.URLError) as e:
                last = e
    raise RuntimeError(f"Keine GPU frei bei RunPod ({last}). Später nochmals oder hier rechnen.")


def delete_pod(pod_id: str, log=print):
    for _ in range(5):
        try:
            rest("DELETE", f"/pods/{pod_id}")
            log("GPU wieder gelöscht (kostet nichts mehr).")
            return
        except Exception as e:  # noqa: BLE001
            if "404" in str(e):
                return
            log(f"Löschen fehlgeschlagen, nochmals: {e}")
            time.sleep(5)


def sweep(max_age_s=3600, log=print):
    """Delete leftover pods of this tool (e.g. the editor crashed while a pod ran)."""
    if not available():
        return
    try:
        pods = rest("GET", "/pods").get("pods") or []
    except Exception as e:  # noqa: BLE001
        log(f"RunPod-Liste nicht lesbar: {e}")
        return
    for p in pods:
        if not (p.get("name") or "").startswith(PREFIX):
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


def render(job_dir: Path, grid: int, photo: Path, args: list[str], dst: Path, progress, log,
           ref: str = "main", setup_timeout=1200, run_timeout=1800, kind: str = "grid"):
    """
    kind "grid": job_dir holds selection_<grid>.json and driver_sel_<grid>/ from analyse_driver.py.
    kind "video": job_dir holds vcrops/ and meta.json from animate.py --prepare (grid is not used).
    """
    token = secrets.token_hex(24)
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
    pod = create_pod(token, ref, log)
    url = f"https://{pod}-8000.proxy.runpod.net"
    try:
        t0, state = time.time(), ""
        log("GPU startet und lädt das Modell (ca. 2–5 Minuten) …")
        while True:
            if time.time() - t0 > setup_timeout:
                raise RuntimeError("GPU wurde nicht rechtzeitig bereit.")
            try:
                h = json.loads(call(url + "/health", token, timeout=20))
                if h["state"] != state:
                    state = h["state"]
                    log(f"GPU: {state}")
                if h["state"] == "ready":
                    break
                if h["state"] == "error":
                    raise RuntimeError("Einrichten auf der GPU fehlgeschlagen:\n" + h["log"][-1500:])
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
                pass  # pod still starting, proxy answers 404/502
            progress(min(0.9, (time.time() - t0) / 300), "GPU startet")
            time.sleep(8)
        call(url + "/input.tar", token, "PUT", buf.getvalue(), timeout=300)
        call(url + "/run", token, "POST", json.dumps({"args": args, "kind": kind}).encode())
        t1, seen = time.time(), 0
        while True:
            if time.time() - t1 > run_timeout:
                raise RuntimeError("GPU-Rechnung dauert zu lange.")
            time.sleep(4)
            try:
                h = json.loads(call(url + "/health", token, timeout=20))
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
                continue
            lines = h["log"].splitlines()
            for line in lines:
                if " progress " in line or line.split(" ", 1)[-1].startswith("progress "):
                    try:
                        a, b = line.rsplit("progress ", 1)[1].split()[0].split("/")
                        if int(a) > seen:
                            seen = int(a)
                            progress(int(a) / int(b), "GPU rechnet")
                    except ValueError:
                        pass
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
                    if m.isfile() and "/" not in m.name and m.name.endswith((".png", ".jpg")):
                        (dst / m.name).write_bytes(t.extractfile(m).read())
                        k += 1
            got += k
            if k < 40:
                break
        log(f"GPU fertig in {time.time() - t0:.0f} s (mit Start).")
    finally:
        delete_pod(pod, log)
