#!/usr/bin/env python3
"""One editor job in video mode: photo + reference video -> a video of the portrait playing it.

    python driver7x7/video_job.py --photo fotos/anna.jpg --video videos/ben.mov --series-dir driver/series/anna-ben \
        --work work/driver/anna-ben --seconds 10 --fps 25 --device cpu

Steps: cut face crops from the video (here, CPU), move the photo frame by frame (here, or on a RunPod
GPU with --device gpu), make the video (H.264 MP4 with the clip's sound when ffmpeg is installed,
else WebM without sound). Result: <series-dir>/video/{portrait.mp4|webm, poster.jpg, settings.json}.
Progress lines "[k/1000] … ~Ns left" are read by edit.py.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import job as J  # noqa: E402  (progress helpers shared with the 7×7 job)

J.SPAN.update({"crops": (0, 80), "gpu": (80, 940), "render": (80, 940), "video": (940, 1000)})


def encode(frames: Path, fps: float, out: Path, sound_from: Path | None, start: float, seconds: float) -> Path:
    """Frames -> video file. Returns the file written."""
    ff = shutil.which("ffmpeg")
    if ff:
        dst = out / "portrait.mp4"
        cmd = [ff, "-y", "-loglevel", "error", "-framerate", f"{fps:.4f}", "-i", str(frames / "f_%05d.jpg")]
        if sound_from:
            cmd += ["-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(sound_from), "-map", "0:v", "-map", "1:a?",
                    "-c:a", "aac", "-b:a", "128k", "-shortest"]
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)]
        if subprocess.run(cmd).returncode == 0 and dst.exists():
            return dst
        J.say("ffmpeg hat das Video nicht geschrieben, nehme WebM.")
    files = sorted(frames.glob("f_*.jpg"))
    h, w = cv2.imread(str(files[0])).shape[:2]
    dst = out / "portrait.webm"
    wr = cv2.VideoWriter(str(dst), cv2.VideoWriter_fourcc(*"VP90"), fps, (w, h))
    if not wr.isOpened():
        raise SystemExit("Video lässt sich nicht schreiben (weder ffmpeg noch VP9 vorhanden).")
    for f in files:
        wr.write(cv2.imread(str(f)))
    wr.release()
    return dst


def stamp(frames: Path, dst: Path, text: str) -> Path:
    """Copies of the frames with a small watermark (bottom right). For accounts that have not paid for the head."""
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    for f in sorted(frames.glob("f_*.jpg")):
        im = cv2.imread(str(f))
        h, w = im.shape[:2]
        scale = max(0.45, w / 900)
        thick = max(1, round(scale * 1.6))
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        x, y = w - tw - round(w * 0.03), h - round(h * 0.03)
        over = im.copy()
        cv2.rectangle(over, (x - th // 2, y - th - th // 2), (x + tw + th // 2, y + th // 2), (0, 0, 0), -1)
        im = cv2.addWeighted(over, 0.35, im, 0.65, 0)
        cv2.putText(im, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), thick, cv2.LINE_AA)
        cv2.imwrite(str(dst / f.name), im, [cv2.IMWRITE_JPEG_QUALITY, 95])
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photo", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--series-dir", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--fps", type=float, default=25)
    ap.add_argument("--exp-mode", choices=("full", "eyes", "none"), default="full")
    ap.add_argument("--max-yaw", type=float, default=22)
    ap.add_argument("--max-pitch", type=float, default=15)
    ap.add_argument("--head", type=float, default=3.6)
    ap.add_argument("--smooth", type=float, default=1.0)
    ap.add_argument("--back", type=float, default=0, help="seconds at the end to go back to the photo's pose (0 = off)")
    ap.add_argument("--fast", action="store_true", help="no sharp-detail step: about 3x faster, softer")
    ap.add_argument("--mask", default="")
    ap.add_argument("--device", choices=("cpu", "gpu"), default="cpu")
    ap.add_argument("--watermark", default="", help="text drawn on the video; the clean video is kept in the work folder")
    ap.add_argument("--ref", default=os.environ.get("LP_GPU_REF", "main"), help="git branch the GPU pod runs")
    a = ap.parse_args()

    py = sys.executable
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    work = Path(a.work) / "video"
    work.mkdir(parents=True, exist_ok=True)
    out = Path(a.series_dir) / "video"
    settings = {"mode": "video", "photo": Path(a.photo).stem, "video": Path(a.video).stem, "start": a.start,
                "seconds": a.seconds, "fps": a.fps, "exp_mode": a.exp_mode, "max_yaw": a.max_yaw, "max_pitch": a.max_pitch,
                "head": a.head, "smooth": a.smooth, "fast": a.fast, "back": a.back, "use_mask": bool(a.mask), "device": a.device}
    J.say(f"Video «{Path(a.series_dir).name}»: {a.seconds:.0f} s, {'GPU bei RunPod' if a.device == 'gpu' else 'hier'}")

    J.run("crops", "Video vorbereiten", [py, "-u", str(HERE / "animate.py"), "--prepare", a.video, "--out", str(work),
                                          "--start", str(a.start), "--seconds", str(a.seconds), "--fps", str(a.fps)])
    meta = json.loads((work / "meta.json").read_text())

    rargs = ["--exp-mode", a.exp_mode, "--max-yaw", str(a.max_yaw), "--max-pitch", str(a.max_pitch), "--head", str(a.head),
             "--smooth", str(a.smooth)] + (["--no-detail"] if a.fast else []) + (["--back", str(a.back)] if a.back > 0 else [])
    if a.mask:
        rargs += ["--region", a.mask]
    frames = work / "vframes"
    shutil.rmtree(frames, ignore_errors=True)
    if a.device == "gpu":
        import gpu
        if not gpu.available():
            raise SystemExit("GPU ist nicht eingerichtet (RUNPOD_API_KEY fehlt).")
        gpu.render(work, 0, Path(a.photo), rargs, frames, lambda f, lab: J.tick("gpu", f, lab), J.say, ref=a.ref, kind="video")
    else:
        J.run("render", "Bilder rechnen", [py, "-u", str(HERE / "animate.py"), a.photo, "--out", str(work), *rargs])

    J.tick("video", 0, "Video schreiben")
    tmp = out.with_name("video.new")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    if a.watermark:  # the person sees the video with a watermark; the clean one waits (lookingportrait/billing.py)
        keep = work / "clean"
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True)
        clean = encode(frames, meta["fps"], keep, Path(a.video), meta["start"], meta["seconds"])
        marked = stamp(frames, work / "vframes-wm", a.watermark)
        f = encode(marked, meta["fps"], tmp, Path(a.video), meta["start"], meta["seconds"])
        shutil.copy(marked / "f_00001.jpg", tmp / "poster.jpg")
        shutil.rmtree(marked, ignore_errors=True)
        if clean.suffix == f.suffix:
            settings.update(clean=str(clean.resolve()), watermark=True)
    else:
        f = encode(frames, meta["fps"], tmp, Path(a.video), meta["start"], meta["seconds"])
        shutil.copy(frames / "f_00001.jpg", tmp / "poster.jpg")
    settings.update(file=f.name, frames=meta["n"], out_fps=meta["fps"], out_seconds=meta["seconds"])
    size_mb = f.stat().st_size / 1e6
    (tmp / "settings.json").write_text(json.dumps(settings, indent=1))
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    shutil.rmtree(frames, ignore_errors=True)  # the frames are large and the video has them
    J.tick("video", 1, "fertig")
    J.say(f"Fertig in {time.time() - J.T0:.0f} s: {f.name}, {size_mb:.1f} MB.")


if __name__ == "__main__":
    main()
