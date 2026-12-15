#!/usr/bin/env python3
"""generate.py, but the slow part (the frames) runs on a RunPod GPU.

    python lookingportrait/gpu_generate.py --from dist/hero/manifest.json [--preview] --work work
    python lookingportrait/gpu_generate.py fotos/anna.jpg --name anna --out dist --full --work work

Same arguments as generate.py. Steps: send photo (+ manifest, mask) to the GPU, run generate.py there, fetch the
frames into work/<name>/, then run generate.py here: it finds all frames ready and only makes the export.
When work/<name>/ already holds every frame but the expressions (--expressions, added later), the GPU makes only
those (generate.py --only-expressions): the portrait itself is not rendered again.
The editor hands a warm GPU in env LP_GPU_POD (see driver7x7/gpu.py); without it a GPU is rented and deleted.
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from driver7x7 import gpu  # noqa: E402

T0 = time.time()


def say(msg):
    print(msg, flush=True)


def tick(frac, label, a=0, b=900):
    """Progress line for edit.py: [k/1000] … ~Ns left (k between a and b)."""
    k = int(a + (b - a) * max(0.0, min(1.0, frac)))
    el = time.time() - T0
    left = int(el / (k / 1000) - el) if k > 30 and "startet" not in label else 0  # no guess while the GPU starts
    say(f"[{k}/1000] {label} ~{left}s left")


def only_faces(argv, work) -> bool:
    """True when the frames in work/<name>/ are all there but the expressions: the GPU then makes only those."""
    cmd = [sys.executable, "-u", str(ROOT / "generate.py"), *argv, "--plan", "--device", "cpu"]
    if "--work" not in argv:
        cmd += ["--work", work]
    try:
        out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300).stdout
        plan = json.loads(re.search(r"^PLAN (\{.*\})$", out, re.M)[1])
    except (TypeError, ValueError, OSError, subprocess.SubprocessError):
        return False  # no answer: render everything, as before
    missing = plan.get("missing") or []
    return not plan.get("fresh") and bool(missing) and all(k.startswith("x-") for k in missing)


def main():
    argv = sys.argv[1:]
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("photo", nargs="?")
    ap.add_argument("--from", dest="from_")
    ap.add_argument("--mask")
    ap.add_argument("--out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--device")
    for flag in ("--name", "--alt", "--expressions"):  # options with a value: the value is not the photo
        ap.add_argument(flag)
    a, _ = ap.parse_known_args(argv)

    files, pod_args = {}, list(argv)

    def swap(flag, value):
        if flag in pod_args:
            i = pod_args.index(flag)
            del pod_args[i:i + 2]
        if value is not None:
            pod_args.extend([flag, value])

    photo = Path(a.photo) if a.photo else None
    if a.from_:
        man = json.loads(Path(a.from_).read_text(encoding="utf-8"))
        if photo is None:
            photo = Path((man.get("settings") or {}).get("photo", ""))
        files["manifest.json"] = Path(a.from_)
        if man.get("mask") and (Path(a.from_).parent / man["mask"]).exists():
            files[man["mask"]] = Path(a.from_).parent / man["mask"]  # generate.py finds it next to the manifest
        swap("--from", "/job/manifest.json")
    if not photo or not photo.is_file():
        raise SystemExit(f"Foto nicht gefunden: {photo}")
    files["photo" + photo.suffix.lower()] = photo
    if a.photo:
        pod_args[pod_args.index(a.photo)] = "/job/photo" + photo.suffix.lower()
    else:
        pod_args.insert(0, "/job/photo" + photo.suffix.lower())
    if a.mask and a.mask != "none":
        files["mask.png"] = Path(a.mask)
        swap("--mask", "/job/mask.png")
    for flag in ("--out", "--work", "--device"):
        swap(flag, None)
    faces = "--preview" not in argv and only_faces(argv, a.work)
    if faces:
        pod_args.append("--only-expressions")
        say("Das Portrait ist schon da: Die GPU macht nur die neue Mimik.")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, p in files.items():
            t.add(p, name)

    say("Rechnet auf der GPU (RunPod).")
    tmp = Path(a.work) / ".gpu-download"
    if tmp.exists():
        for f in tmp.iterdir():
            f.unlink()
    h = gpu.run_job(buf.getvalue(), {"args": pod_args, "kind": "generate", "parts": os.environ.get("LP_GPU_PARTS", "")}, tmp,
                    lambda f, lab: tick(f, lab, 0, 150) if lab == "GPU startet" else tick(f, lab, 150, 900), say,
                    ref=os.environ.get("LP_GPU_REF", "main"))
    name = h.get("out_name")
    if not name:
        raise SystemExit("Die GPU hat keinen Bilder-Ordner geliefert.")

    # move the frames into work/<name>/; the settings stamp names the photo by path: use the path here
    frames = Path(a.work) / name
    frames.mkdir(parents=True, exist_ok=True)
    if faces:  # the frames here stay (and their settings stamp): add only the new faces
        got = 0
        for f in tmp.iterdir():
            if f.name.startswith("x-") and f.name.endswith(".png"):
                os.replace(f, frames / f.name)
                got += 1
            else:
                f.unlink()
        tmp.rmdir()
        say(f"{got} Mimik-Bilder von der GPU geholt.")
    else:
        for f in [*frames.glob("*.png"), *frames.glob("*.npy")]:
            f.unlink()
        st = json.loads((tmp / "settings.json").read_text())
        st["photo"] = str(photo.resolve())
        for f in tmp.iterdir():
            if f.name != "settings.json":
                os.replace(f, frames / f.name)
        (tmp / "settings.json").unlink()
        (frames / "settings.json").write_text(json.dumps(st, indent=2))
        tmp.rmdir()
        say(f"{len(list(frames.glob('*.png')))} Bilder von der GPU geholt.")

    # export here (generate.py sees every frame is done and only packs them)
    tick(0, "Bilder speichern", 900, 1000)
    cmd = [sys.executable, "-u", str(ROOT / "generate.py"), *argv, "--device", "cpu"]
    if "--work" not in argv:
        cmd += ["--work", a.work]
    env = dict(os.environ, LP_JOB_DEVICE="gpu", LP_JOB_STARTED=os.environ.get("LP_JOB_STARTED") or str(T0))
    env.setdefault("LP_JOB_GPU", (gpu.given_pod() or {}).get("gpu") or "")
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)
    for line in p.stdout:
        m = re.search(r", (\d+) to render", line)
        if m and int(m[1]):  # settings differ from the GPU's: never fall back to slow CPU rendering here
            p.kill()
            raise SystemExit(f"Interner Fehler: {m[1]} Bilder fehlen nach der GPU. Bitte nochmals starten.")
        say(line.rstrip())
    if p.wait():
        raise SystemExit(f"Export: Fehler (exit {p.returncode})")
    tick(1, "fertig", 900, 1000)
    say(f"Fertig in {time.time() - T0:.0f} s.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as e:  # GPU or network trouble: a short message, not a traceback
        raise SystemExit(f"GPU-Fehler: {e}")
