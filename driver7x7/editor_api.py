"""The editor's reference-video part (web/driver.html): video mode and the 7×7 grid. Called from edit.py's request handler.

Data on the server (under --data):
  fotos/<name>.<ext>            photos (shared with the normal editor)
  fotos/<name>-mask7x7.png      painted area that may move (optional)
  driver/videos/<name>.<ext>    reference videos (production only, never in an export)
  driver/series/<name>/{preview,full}/   results: demo/ (player + assets), pose_map.png, settings.json
  driver/series/<name>/video/            video mode: portrait.mp4 (or .webm), poster.jpg, settings.json
  work/driver/<series>/, work/driver-video/<video>/   caches
"""
import io
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import cv2
from PIL import Image

from . import gpu
from lookingportrait import storage

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}$")
PHOTO_TYPES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp"}
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm")
MAX_VIDEO = 800 * 1024 * 1024
HERE = Path(__file__).resolve().parent
VIDEO_SCRIPT = "driver7x7/video_job.py"  # a test swaps it for a fake
SAMPLES = HERE / "samples"  # ready-made reference clips for the light editor (sources: samples/QUELLEN.md)
SAMPLE_LABELS = {"staunen-lachen": "Staunen und lachen", "staunen-zwinkern": "Staunen und zwinkern", "zwinkern": "Zwinkern"}


def clean(name: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", (name or "").lower()).strip("-")[:60]


def here():
    """How this machine renders: Apple chip (MPS), NVIDIA GPU, or plain CPU (the server)."""
    try:
        import torch
        if torch.cuda.is_available():
            return {"kind": "cuda", "label": "Hier mit der NVIDIA-Grafikkarte (gratis, schnell)"}
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return {"kind": "mps", "label": "Hier auf diesem Mac mit dem Apple-Chip (gratis, ca. 1 Min. Vorschau / 3–5 Min. alle 49)"}
    except Exception:  # noqa: BLE001
        pass
    return {"kind": "cpu", "label": "Hier auf dem Prozessor (gratis, ca. 2 Min. Vorschau / 8–15 Min. alle 49)"}


def steady_mp4(src: Path):
    """Any video -> H.264 MP4 with a steady 25 frames per second (sound kept). None if ffmpeg is missing or fails."""
    ff = shutil.which("ffmpeg")
    if not ff:
        return None
    dst = src.with_name(src.name + ".mp4")
    cmd = [ff, "-y", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", "fps=25,scale=trunc(iw/2)*2:trunc(ih/2)*2",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dst)]
    try:
        ok = subprocess.run(cmd, timeout=900).returncode == 0 and dst.exists() and dst.stat().st_size > 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    if not ok:
        dst.unlink(missing_ok=True)
        return None
    src.unlink()
    return dst


class DriverAPI:
    def __init__(self, data: Path):
        self.data = data
        self.fotos = data / "fotos"
        self.videos = data / "driver" / "videos"
        self.series = data / "driver" / "series"
        self.work = data / "work"
        for d in (self.fotos, self.videos, self.series):
            d.mkdir(parents=True, exist_ok=True)
        self._vinfo = {}

    # ---- listing
    def photos(self):
        out = []
        for p in sorted(self.fotos.iterdir()):
            if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and not p.stem.endswith(("-mask7x7", "-mask")):
                out.append(self.photo_obj(p))
        return out

    def photo_obj(self, p: Path):
        storage.ensure(p)  # the page needs the real size of the picture
        try:
            with Image.open(p) as im:
                w, h = im.size
        except OSError:
            w = h = 0
        m = self.fotos / f"{p.stem}-mask7x7.png"
        return {"name": p.stem, "url": f"/driver-files/fotos/{p.name}?t={int(p.stat().st_mtime)}",
                "mask_url": f"/driver-files/fotos/{m.name}?t={int(m.stat().st_mtime)}" if m.exists() else None,
                "w": w, "h": h}

    def video_obj(self, p: Path):
        key = (p.name, p.stat().st_mtime)
        if storage.read_marker(p):  # the video is only in the bucket: it comes back when it is played or used
            return {"name": p.stem, "url": f"/driver-files/videos/{p.name}", "size_mb": round(storage.size(p) / 1e6, 1),
                    "seconds": self._vinfo.get(key)}
        if key not in self._vinfo:
            cap = cv2.VideoCapture(str(p))
            fps = cap.get(cv2.CAP_PROP_FPS) or 30
            n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            self._vinfo[key] = round(n / fps, 1) if fps else None
        return {"name": p.stem, "url": f"/driver-files/videos/{p.name}", "size_mb": round(p.stat().st_size / 1e6, 1),
                "seconds": self._vinfo[key]}

    def series_obj(self, d: Path):
        def part(kind):
            k = d / kind
            if not (k / "demo" / "assets" / "frames.json").exists():
                return None
            base = f"/driver-files/series/{d.name}/{kind}"
            o = {"contact": f"{base}/demo/assets/contact_sheet.jpg?t={int(k.stat().st_mtime)}",
                 "demo": f"{base}/demo/index.html", "pose_map": f"{base}/pose_map.png"}
            try:
                chk = json.loads((k / "demo" / "assets" / "check.json").read_text())
                o.update(check_ok=sum(1 for r in chk if r.get("ok")), check_total=len(chk))
            except (OSError, ValueError):
                pass
            if kind == "full":
                o["zip"] = f"/api/driver/series/{d.name}/zip"
                o["size_mb"] = round(sum(storage.size(f) for f in (k / "demo" / "assets" / "frames").glob("*.webp")) / 1e6, 1)
            return o
        video = None
        try:
            vs = json.loads((d / "video" / "settings.json").read_text())
            f = d / "video" / vs["file"]
            base = f"/driver-files/series/{d.name}/video"
            video = {"url": f"{base}/{f.name}?t={int(f.stat().st_mtime)}", "poster": f"{base}/poster.jpg?t={int(f.stat().st_mtime)}",
                     "file": f.name, "size_mb": round(storage.size(f) / 1e6, 1), "seconds": vs.get("out_seconds"),
                     "fps": vs.get("out_fps"), "settings": {k: v for k, v in vs.items() if k != "clean"}}
        except (OSError, ValueError, KeyError):
            pass
        settings = {}
        for kind in ("full", "preview"):
            try:
                settings = json.loads((d / kind / "settings.json").read_text())
                break
            except (OSError, ValueError):
                pass
        return {"name": d.name, "settings": settings, "preview": part("preview"), "full": part("full"), "video": video,
                "updated": int(max((p.stat().st_mtime for p in d.iterdir()), default=d.stat().st_mtime))}

    def listing(self):
        series = [self.series_obj(d) for d in self.series.iterdir() if d.is_dir() and NAME.match(d.name)]
        series.sort(key=lambda s: -s["updated"])
        samples = [{**self.video_obj(p), "url": f"/driver-files/samples/{p.name}", "label": SAMPLE_LABELS.get(p.stem, p.stem)}
                   for p in sorted(SAMPLES.glob("*.mp4"))] if SAMPLES.is_dir() else []
        return {"here": here(), "photos": self.photos(), "samples": samples,
                "videos": [self.video_obj(p) for p in sorted(self.videos.iterdir()) if p.suffix.lower() in VIDEO_EXT],
                "series": series,
                "gpu": {"available": gpu.available(),
                        "note": "RunPod RTX 4090 o. ä. Die GPU-Rechnungen teilen sich eine GPU. Sie bleibt nach der letzten Rechnung noch ein paar Minuten an, dann wird sie gelöscht."
                        if gpu.available() else "GPU ist nicht eingerichtet (RUNPOD_API_KEY fehlt auf dem Server)."}}

    # ---- requests; each returns True when it answered
    def get(self, h, path) -> bool:
        if path == "/web/aufnahmehilfe.html":
            h.file(HERE, "aufnahmehilfe.html")
        elif path == "/api/driver":
            h.json(self.listing())
        elif path.startswith("/driver-files/"):
            rel = path[len("/driver-files/"):]
            top, _, rest = rel.partition("/")
            base = {"fotos": self.fotos, "videos": self.videos, "series": self.series, "samples": SAMPLES}.get(top)
            if not base:
                h.send(404, "nicht gefunden")
            else:
                h.file(base, rest)
        elif m := re.match(r"^/api/driver/series/([^/]+)/zip$", path):
            d = self.series / m[1] / "full" / "demo"
            if not NAME.match(m[1]) or not d.is_dir():
                return h.send(404, "nicht gefunden") or True
            storage.ensure(d)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for f in sorted(d.rglob("*")):
                    if f.is_file() and f.name not in ("check.json", "contact_sheet.jpg"):
                        z.write(f, f"{m[1]}/{f.relative_to(d)}")
            h.send(200, buf.getvalue(), "application/zip", {"Content-Disposition": f'attachment; filename="{m[1]}-7x7.zip"'})
        else:
            return False
        return True

    def post(self, h, path, jobs) -> bool:
        q = parse_qs(urlparse(h.path).query)
        if path == "/api/driver/photo":
            name = clean(q.get("name", [""])[0])
            if not NAME.match(name):
                return h.send(400, "Name fehlt: nur Buchstaben, Zahlen und - erlaubt.") or True
            try:
                img = h.body()
            except ValueError:
                return h.send(413, "Foto zu gross (max. 60 MB).") or True
            ext = next((e for sig, e in PHOTO_TYPES.items() if img.startswith(sig)), None)
            if not ext or (ext == ".webp" and img[8:12] != b"WEBP"):
                return h.send(400, "Bitte ein JPG, PNG oder WebP hochladen.") or True
            for old in self.fotos.glob(name + ".*"):
                old.unlink()
            p = self.fotos / (name + ext)
            p.write_bytes(img)
            h.json(self.photo_obj(p))
        elif path == "/api/driver/video":
            name = clean(q.get("name", [""])[0])
            n = int(h.headers.get("Content-Length") or 0)
            if not NAME.match(name):
                return h.send(400, "Name fehlt: nur Buchstaben, Zahlen und - erlaubt.") or True
            if n > MAX_VIDEO:
                return h.send(413, "Video zu gross (max. 800 MB).") or True
            tmp = self.videos / f".{name}.upload"
            with open(tmp, "wb") as f:  # stream to disk, not into memory
                left = n
                while left:
                    chunk = h.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            head = tmp.read_bytes()[:16] if tmp.stat().st_size else b""
            ext = ".webm" if head.startswith(b"\x1a\x45\xdf\xa3") else (".mov" if b"qt  " in head else ".mp4")
            if b"ftyp" not in head and ext != ".webm":
                tmp.unlink()
                return h.send(400, "Bitte ein MP4-, MOV- oder WebM-Video hochladen.") or True
            cap = cv2.VideoCapture(str(tmp))
            ok = cap.read()[0]
            cap.release()
            if not ok:
                tmp.unlink()
                return h.send(400, "Das Video lässt sich nicht lesen. Bitte als MP4 (H.264) exportieren.") or True
            # a browser recording (or any WebM) has a changing frame rate and often no length in the file;
            # the video job needs a steady rate, so turn it into a 25 fps MP4 when ffmpeg is there
            if q.get("rec", [""])[0] == "1" or ext == ".webm":
                mp4 = steady_mp4(tmp)
                if mp4:
                    tmp, ext = mp4, ".mp4"
            for old in self.videos.glob(name + ".*"):
                old.unlink()
            p = self.videos / (name + ext)
            os.replace(tmp, p)
            for t in self.videos.glob(f".{name}.upload*"):
                t.unlink()
            h.json(self.video_obj(p))
        elif path == "/api/driver/run":
            try:
                b = json.loads(h.body() or b"{}")
            except ValueError:
                return h.send(400, "kein gültiges JSON") or True
            series, photo, video = clean(b.get("series")), b.get("photo", ""), b.get("video", "")
            if not (NAME.match(series) and NAME.match(photo) and NAME.match(video)):
                return h.send(400, "Name von Serie, Foto oder Video fehlt.") or True
            ph = next((p for p in self.fotos.glob(photo + ".*") if p.suffix.lower() in (".jpg", ".png", ".webp")), None)
            vdir = SAMPLES if b.get("sample") else self.videos  # sample = one of the ready-made clips
            vi = next((p for p in vdir.glob(video + ".*") if p.suffix.lower() in VIDEO_EXT), None)
            if not ph or not vi:
                return h.send(404, "Foto oder Video nicht gefunden.") or True
            storage.ensure(ph), storage.ensure(vi)
            refused = getattr(jobs, "gpu_refused", lambda: None)
            if b.get("device") in (None, "", "auto"):  # the standard: the GPU when this account may use it
                b["device"] = "gpu" if gpu.available() and not refused() else "cpu"
            device = "gpu" if b.get("device") == "gpu" else "cpu"
            if device == "gpu" and not gpu.available():
                return h.send(409, "GPU ist nicht eingerichtet.") or True
            if device == "gpu" and (why := getattr(jobs, "gpu_refused", lambda: None)()):
                return h.send(402, why) or True
            grid = 7 if int(b.get("grid", 3)) == 7 else 3
            num = lambda k, d, lo, hi: str(max(lo, min(hi, float(b.get(k, d)))))
            video_mode = b.get("mode") == "video"
            if not video_mode and getattr(jobs, "video_only", False):  # free trial: the 7×7 grid is not part of it
                return h.send(403, "Das geht in deinem Konto nicht.") or True
            if video_mode:
                args = ["--photo", str(ph), "--video", str(vi), "--series-dir", str(self.series / series),
                        "--start", num("start", 0, 0, 3600), "--seconds", num("seconds", 10, 1, 60),
                        "--fps", num("fps", 25, 5, 30), "--smooth", num("smooth", 1, 0, 4),
                        "--exp-mode", b.get("exp_mode") if b.get("exp_mode") in ("full", "eyes", "none") else "full",
                        "--max-yaw", num("max_yaw", 22, 4, 30), "--max-pitch", num("max_pitch", 15, 3, 20),
                        "--head", num("head", 3.6, 2.0, 4.5), "--device", device] + (["--fast"] if b.get("fast") else [])
                if float(b.get("back") or 0) > 0:  # the end glides back to the photo (needed to play it inside the portrait)
                    args += ["--back", num("back", 0.6, 0.2, 2)]
                if mark := getattr(jobs, "watermark", lambda p: "")(photo):  # free trial (lookingportrait/billing.py)
                    args += ["--watermark", mark]
            else:
                args = ["--photo", str(ph), "--video", str(vi), "--series-dir", str(self.series / series),
                        "--cache-dir", str(self.work / "driver-video" / video), "--grid", str(grid),
                        "--exp-mode", "full" if b.get("exp_mode") == "full" else "eyes",
                        "--max-yaw", num("max_yaw", 14, 4, 30), "--max-pitch", num("max_pitch", 10, 3, 20),
                        "--head", num("head", 3.6, 2.0, 4.5), "--device", device]
            if b.get("use_mask"):
                m = self.fotos / f"{photo}-mask7x7.png"
                if not m.exists():
                    return h.send(409, "Für dieses Foto ist kein Bereich gespeichert.") or True
                args += ["--mask", str(m)]
            script = VIDEO_SCRIPT if video_mode else "driver7x7/job.py"
            what = "Video" if video_mode else "7x7"
            detail = (f"Video {float(b.get('seconds', 10)):g} s" if video_mode else ("Vorschau 9" if grid == 3 else "alle 49"))
            jobs.add(f"{what} {series}", args, self.work / "driver" / series, script=script, device=device, page="driver",
                     label=f"{series}: {detail}")
            h.json({**jobs.legacy("driver"), "device": device})
        else:
            return False
        return True

    def mask(self, h, method) -> bool:
        q = parse_qs(urlparse(h.path).query)
        photo = q.get("photo", [""])[0]
        p = next((x for x in self.fotos.glob(photo + ".*") if x.suffix.lower() in (".jpg", ".png", ".webp")), None) \
            if NAME.match(photo) else None
        if not p:
            return h.send(404, "Foto nicht gefunden") or True
        m = self.fotos / f"{photo}-mask7x7.png"
        if method == "PUT":
            png = h.body()
            if not png.startswith(b"\x89PNG"):
                return h.send(400, "Bereich muss PNG sein") or True
            m.write_bytes(png)
        else:
            m.unlink(missing_ok=True)
        h.json(self.photo_obj(p))
        return True
