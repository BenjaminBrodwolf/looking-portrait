#!/usr/bin/env python3
"""One editor job: photo + reference video -> 9 (preview) or 49 frames -> demo folder.

    python driver7x7/job.py --photo fotos/hero.webp --video videos/ben.mp4 --series-dir driver/series/hero-ben \
        --work work/driver/hero-ben --grid 3 --exp-mode eyes --max-yaw 14 --max-pitch 10 --device cpu

Steps: measure the video (cached per video), pick frames, move the photo (here on the CPU, or on a
RunPod GPU with --device gpu), export WebP + frames.json + check + contact sheet, copy the demo player.
Progress lines "[k/1000] … ~Ns left" are read by edit.py.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
T0 = time.time()
SPAN = {"measure": (0, 250), "gpu": (250, 950), "render": (250, 950), "export": (950, 1000)}


def say(msg):
    print(msg, flush=True)


def tick(phase, frac, label):
    a, b = SPAN[phase]
    k = int(a + (b - a) * max(0.0, min(1.0, frac)))
    el = time.time() - T0
    left = int(el / (k / 1000) - el) if k > 20 else 0
    say(f"[{k}/1000] {label} ~{left}s left")


def run(phase, label, cmd):
    say("$ " + " ".join(Path(c).name if i < 2 else c for i, c in enumerate(cmd)))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout:
        m = re.match(r"progress (\d+)/(\d+)", line)
        if m:
            tick(phase, int(m[1]) / max(1, int(m[2])), label)
        elif line.strip() and not re.match(r"^[WIE]\d{4} |WARNING: All|INFO: ", line):
            say(line.rstrip())
    if p.wait():
        raise SystemExit(f"{label}: Fehler (exit {p.returncode})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photo", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--series-dir", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--grid", type=int, choices=(3, 7), default=3)
    ap.add_argument("--exp-mode", choices=("eyes", "full", "none"), default="eyes")
    ap.add_argument("--max-yaw", type=float, default=14)
    ap.add_argument("--max-pitch", type=float, default=10)
    ap.add_argument("--head", type=float, default=3.6, help="area the AI moves (3.6 = whole head with hair)")
    ap.add_argument("--mask", default="")
    ap.add_argument("--cache-dir", default="", help="per-video measurement cache")
    ap.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    ap.add_argument("--ref", default=os.environ.get("LP_GPU_REF", "main"), help="git branch the GPU pod runs")
    a = ap.parse_args()

    py = sys.executable
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # Apple chip: ops MPS lacks run on the CPU
    kind = "full" if a.grid == 7 else "preview"
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    out = Path(a.series_dir) / kind
    settings = {"photo": Path(a.photo).stem, "video": Path(a.video).stem, "grid": a.grid, "exp_mode": a.exp_mode,
                "max_yaw": a.max_yaw, "max_pitch": a.max_pitch, "head": a.head, "use_mask": bool(a.mask), "device": a.device}
    say(f"Serie «{Path(a.series_dir).name}»: {'Vorschau, 9 Bilder' if a.grid == 3 else 'alle 49 Bilder'}, "
        f"{'GPU bei RunPod' if a.device == 'gpu' else 'Server-CPU'}")

    # 1. measure the video and pick frames (always here: cheap, and the GPU then needs only 49 small crops)
    run("measure", "Video messen", [py, "-u", str(HERE / "analyse_driver.py"), a.video, "--out", str(work),
                                    "--grid", str(a.grid)] + (["--cache-dir", a.cache_dir] if a.cache_dir else []))

    # 2. move the photo
    rargs = ["--exp-mode", a.exp_mode, "--max-yaw", str(a.max_yaw), "--max-pitch", str(a.max_pitch), "--head", str(a.head)]
    if a.mask:
        rargs += ["--region", a.mask]
    frames = work / f"lp_{a.grid}"
    shutil.rmtree(frames, ignore_errors=True)
    if a.device == "gpu":
        sys.path.insert(0, str(HERE))
        import gpu
        if not gpu.available():
            raise SystemExit("GPU ist nicht eingerichtet (RUNPOD_API_KEY fehlt).")
        gpu.render(work, a.grid, Path(a.photo), rargs, frames, lambda f, lab: tick("gpu", f, lab), say, ref=a.ref)
    else:
        run("render", "Bilder rechnen", [py, "-u", str(HERE / "render_driver.py"), a.photo, "--grid", str(a.grid),
                                         "--out", str(work), *rargs])

    # 3. export into a fresh demo folder
    tick("export", 0, "Bilder speichern")
    tmp = out.with_name(kind + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "demo").mkdir(parents=True)
    for f in ("index.html", "styles.css", "looking-portrait-7x7.js", "README.md"):
        shutil.copy(HERE / "demo" / f, tmp / "demo" / f)
    run("export", "Bilder speichern", [py, "-u", str(HERE / "export.py"), str(frames), "--grid", str(a.grid),
                                        "--out", str(tmp / "demo" / "assets"),
                                        "--selection", str(work / f"selection_{a.grid}.json")])
    shutil.copy(work / f"pose_map_{a.grid}.png", tmp / "pose_map.png")
    (tmp / "settings.json").write_text(json.dumps(settings, indent=1))
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    tick("export", 1, "fertig")
    say(f"Fertig in {time.time() - T0:.0f} s.")


if __name__ == "__main__":
    main()
