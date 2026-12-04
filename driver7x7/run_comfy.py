#!/usr/bin/env python3
"""Step 2: let local ComfyUI + ComfyUI-LivePortraitKJ move the portrait like the chosen driver frames.

    python driver7x7/run_comfy.py input/portrait.png --grid 3 --comfy ~/ComfyUI

- Starts ComfyUI (CPU or GPU, whatever it finds) if it does not answer on --port yet.
- Sends the workflow in driver7x7/workflow_api.json (also loadable in the ComfyUI web UI).
- The source face crop uses the "LP7x7 MediaPipe-only Cropper" from driver7x7/comfy_nodes:
  no InsightFace, no landmark.onnx.
- Writes full-size frames to <out>/comfy_<grid>/x{X}_y{Y}.png
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def api(port, path, data=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def ensure_comfy(comfy, port, log):
    try:
        api(port, "/system_stats")
        return None
    except Exception:
        pass
    nodes = comfy / "custom_nodes"
    link = nodes / "lp7x7_nodes"
    if not link.exists():
        link.symlink_to(HERE / "comfy_nodes")
    args = [sys.executable, "main.py", "--listen", "127.0.0.1", "--port", str(port), "--disable-auto-launch"]
    try:
        import torch
        if not torch.cuda.is_available() and not torch.backends.mps.is_available():
            args.append("--cpu")
    except Exception:
        args.append("--cpu")
    proc = subprocess.Popen(args, cwd=comfy, stdout=open(log, "w"), stderr=subprocess.STDOUT)
    for _ in range(180):
        time.sleep(1)
        try:
            api(port, "/system_stats")
            return proc
        except Exception:
            if proc.poll() is not None:
                raise SystemExit(f"ComfyUI ist abgestürzt, siehe {log}")
    raise SystemExit("ComfyUI startet nicht")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("portrait")
    ap.add_argument("--grid", type=int, choices=(3, 7), default=7)
    ap.add_argument("--out", default=str(ROOT / "work" / "7x7"))
    ap.add_argument("--comfy", default=str(Path.home() / "ComfyUI"))
    ap.add_argument("--port", type=int, default=8188)
    args = ap.parse_args()

    out, comfy = Path(args.out).resolve(), Path(args.comfy).expanduser().resolve()
    sel = json.loads((out / f"selection_{args.grid}.json").read_text())["selection"]
    proc = ensure_comfy(comfy, args.port, out / "comfyui.log")

    Image.open(args.portrait).convert("RGB").save(comfy / "input" / "lp7x7_portrait.png")
    wf = json.loads((HERE / "workflow_api.json").read_text())
    wf["5"]["inputs"]["directory"] = str(out / f"driver_sel_{args.grid}")
    prefix = f"lp7x7_g{args.grid}_{int(time.time())}"
    wf["8"]["inputs"]["filename_prefix"] = prefix
    pid = api(args.port, "/prompt", {"prompt": wf})["prompt_id"]
    print("ComfyUI job", pid)
    t0 = time.time()
    while True:
        time.sleep(3)
        hist = api(args.port, f"/history/{pid}")
        if pid in hist:
            st = hist[pid]["status"]
            if st.get("status_str") == "error":
                raise SystemExit(json.dumps(st.get("messages"), indent=1)[-3000:])
            if st.get("completed"):
                break
    print(f"fertig in {time.time() - t0:.0f} s")
    imgs = hist[pid]["outputs"]["8"]["images"]
    if len(imgs) != len(sel):
        raise SystemExit(f"{len(imgs)} Bilder statt {len(sel)}")
    dst = out / f"comfy_{args.grid}"
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir()
    for s, im in zip(sel, imgs):  # same order as the driver batch
        shutil.copy(comfy / "output" / im.get("subfolder", "") / im["filename"], dst / f"x{s['x']}_y{s['y']}.png")
    if proc:
        proc.terminate()
    print("→", dst)


if __name__ == "__main__":
    main()
