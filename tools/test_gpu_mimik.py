#!/usr/bin/env python3
"""
Adding the faces ("Mimik") to a finished portrait on the GPU renders ONLY the faces.

A real, small render (needs ./setup.sh; about 8 minutes on a CPU). No GPU is rented: the «pod» is
generate.py in another folder on this machine, started the way driver7x7/gpu_worker.py starts it.

    python tools/test_gpu_mimik.py [photo.jpg]

Steps: 1. a portrait without faces (the frames stay in work/).  2. `generate.py --plan` says only the faces
are missing.  3. lookingportrait/gpu_generate.py, the faces asked in the manifest (next_render): the pod gets `--only-expressions`,
makes only x-* frames, the frames on the «server» are not touched, the export has the 3 faces.
4. The same on the server alone (the CPU way) gives the same pictures.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.pop("RUNPOD_API_KEY", None)  # never rent a GPU in a test
os.environ.pop("LP_GPU_POD", None)
from driver7x7 import gpu  # noqa: E402
from driver7x7.gpu_worker import RESULT_EXT  # noqa: E402
from lookingportrait import gpu_generate  # noqa: E402

fails = 0


def check(ok, name, info=""):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'}  {name}  {'' if ok else info}", flush=True)
    fails += not ok


def gen(*args, cwd):
    r = subprocess.run([sys.executable, "-u", str(ROOT / "generate.py"), *map(str, args)], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"generate.py {' '.join(map(str, args))}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def digest(d: Path, pattern="*.png") -> dict:
    return {f.name: hashlib.sha1(f.read_bytes()).hexdigest() for f in sorted(d.glob(pattern))}


def main():
    photo = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site" / "demo" / "v3" / "hero-poster.webp"
    if not photo.is_file():
        photo = next((ROOT / "site" / "demo").rglob("*poster*.webp"))
    tmp = Path(tempfile.mkdtemp(prefix="lp-gpu-mimik-"))
    dist, work, pod = tmp / "dist", tmp / "work", tmp / "pod"
    small = ["--grid", 3, "--size", 256, "--max-side", 800, "--full"]

    # 1. the portrait, without faces
    gen(photo, "--name", "t", *small, "--out", dist, "--work", work, cwd=tmp)
    man = dist / "t" / "manifest.json"
    before = digest(work / "t")
    stamp = (work / "t" / "settings.json").read_text()
    check(before and not any(k.startswith("x-") for k in before) and "mimik" not in json.loads(man.read_text()),
          "portrait without faces: frames are in work/, no x- frame")

    # 2. the plan
    plan = json.loads(re.search(r"^PLAN (\{.*\})$", gen("--from", man, "--plan", "--work", work, cwd=tmp), re.M)[1])
    check(not plan["missing"] and not plan["fresh"], "--plan, nothing new asked: nothing is missing", str(plan))
    plan = json.loads(re.search(r"^PLAN (\{.*\})$", gen("--from", man, "--expressions", "alle", "--plan", "--work", work, cwd=tmp), re.M)[1])
    check(plan["missing"] == ["x-brauen", "x-zwinkern", "x-skeptisch"] and not plan["fresh"], "--plan with faces: only the faces are missing", str(plan))
    check(digest(work / "t") == before, "--plan changes no frame")
    # the way the editor asks: the wish is saved in the manifest («Mimik dazu erstellen»), the job gets only --from
    man.write_text(json.dumps({**json.loads(man.read_text()), "next_render": {"expressions": "alle"}}))
    argv = ["--from", str(man), "--work", str(work)]
    check(gpu_generate.only_faces(argv, str(work)) is True, "gpu_generate: sees that only the faces are missing")
    check(gpu_generate.only_faces([*argv, "--yaw", "9"], str(work)) is False,
          "gpu_generate: other values too (yaw) -> everything is rendered, as before")
    cp = tmp / "work-cpu"
    shutil.copytree(work, cp)  # for step 4

    # 3. the GPU job, with this machine as the pod
    seen = {}

    def run_job(tar, body, dst, progress, log, ref="main", **_):
        job = pod / "job"
        shutil.rmtree(pod, ignore_errors=True)
        job.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(job)
        args = [a.replace("/job/", str(job) + "/") for a in body["args"]]
        seen.update(args=body["args"], kind=body["kind"])
        for k in range(2):  # two parts, as the worker does
            gen(*args, "--device", "cpu", "--work", job / "work", "--out", job / "out", "--part", f"{k}/2", cwd=tmp)
        out = next(d for d in (job / "work").iterdir() if d.is_dir())
        seen["files"] = sorted(f.name for f in out.iterdir())
        dst.mkdir(parents=True, exist_ok=True)
        for f in out.iterdir():
            if f.name.endswith(RESULT_EXT):
                shutil.copy(f, dst / f.name)
        return {"out_name": out.name}

    gpu.run_job = run_job
    old_argv, sys.argv = sys.argv, ["gpu_generate.py", *argv]
    try:
        gpu_generate.main()
    finally:
        sys.argv = old_argv
    made = [f for f in seen["files"] if f.endswith(".png") and f not in ("source.png", "poster.png")]
    check("--only-expressions" in seen["args"] and seen["kind"] == "generate", "the pod is asked for the faces only", str(seen.get("args")))
    check(len(made) == 27 and all(f.startswith("x-") for f in made), "the pod made 27 face frames (3 faces x 9 poses) and no other frame", str(made))
    after = digest(work / "t")
    check({k: v for k, v in after.items() if not k.startswith("x-")} == before and (work / "t" / "settings.json").read_text() == stamp,
          "the frames of the portrait on the server are untouched")
    m = json.loads(man.read_text())
    check(list(m.get("mimik") or {}) == ["brauen", "zwinkern", "skeptisch"] and m["settings"].get("expressions") == "alle"
          and all((dist / "t" / f[k]).stat().st_size > 500 for f in m["mimik"].values() for k in ("img", "flow")),
          "export: the portrait has the 3 faces", str(m.get("mimik")))
    check(m["render"]["where"] == "gpu", "the render is noted as a GPU render")

    # 4. the same on the server alone
    out = gen("--from", man, "--expressions", "alle", "--work", cp, "--out", tmp / "dist-cpu", cwd=tmp)
    check(", 9 to render" in out, "server alone: 9 poses to do (only their faces)")
    a, b = digest(cp / "t", "x-*.png"), digest(work / "t", "x-*.png")
    check(len(a) == 27 and a == b, "server alone: the same 27 face pictures as from the pod")

    # a quick test keeps the wish for faces (the full render after it makes them)
    gen(photo, "--name", "q", "--preview", "--expressions", "alle", "--size", 256, "--max-side", 800, "--full", "--no-body", "--eyes", "photo",
        "--out", dist, "--work", work, cwd=tmp)
    q = json.loads((dist / "q-preview" / "manifest.json").read_text())
    check("mimik" not in q and q["settings"].get("expressions") == "alle", "quick test: no faces made, but the wish is kept")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'FEHLER: ' + str(fails) if fails else 'alles ok'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
