"""
The 3D variant in the editor (web/3d.html): list, make from a photo, save the feel, ZIP, delete.
3D heads live in <space>/dist3d/<name>/ – apart from the normal heads in dist/, so nothing old changes.
"""
import io
import json
import re
import shutil
import threading
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import storage
from .paths import WEB

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
PHOTO_TYPES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp"}
PLAYER_KEYS = {"yaw": (0, 45), "pitch": (0, 35), "ease": (0.01, 1), "depth": (0, 2), "parallax": (0, 1), "light": (0, 2),
               "camera": (0, 3), "perspective": (0.5, 3), "eyes": (0, 2)}
BUILD = threading.Lock()   # one photo at a time: the depth AI uses all CPU cores
VIDEO_SIGS = (b"ftyp", b"\x1aE\xdf\xa3")   # mp4/mov (at byte 4), webm (at byte 0)
MAX_CLIPS = 4
JOBS: dict = {}            # (folder, name) -> {"state": "building" | "error", "msg": …}: key models from video take about a minute

PAGE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} – Looking Portrait 3D</title>
<style>html,body{{margin:0;min-height:100%;background:#111;display:grid;place-items:center}}
looking-portrait-3d{{width:min(100vw,calc(100vh*{w}/{h}))}}</style></head>
<body>
<script src="looking-portrait-3d.js" defer></script>
<looking-portrait-3d manifest="head3d.json" alt="{alt}"></looking-portrait-3d>
</body></html>
"""

README = """Looking Portrait 3D – {name}

Einbauen in deine Webseite:

1. Lade diesen Ordner auf deinen Server (z. B. nach /{name}/).
2. Setze diese zwei Zeilen in deine Seite:

   <script src="/{name}/looking-portrait-3d.js" defer></script>
   <looking-portrait-3d manifest="/{name}/head3d.json" alt="Porträt"></looking-portrait-3d>

Die Breite stellst du mit CSS ein (z. B. style="width:600px"). Die Höhe passt sich an.
Zum Testen: standalone.html doppelklicken (alles in einer Datei).
index.html braucht einen Webserver.

Optionen (als Attribut am Element): yaw, pitch, ease, depth, parallax, light, mode="orbit",
look-at="#kaufen" (schaut bei Ruhe zu diesem Element). Erklärt oben in looking-portrait-3d.js.

Gemacht mit: {tools}
"""


def standalone(d: Path, meta: dict) -> str:
    """One HTML file with everything inside (images as data: URLs). Good to send to someone or to test."""
    import base64
    mime = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg"}
    m = dict(meta)
    uri = lambda name: f"data:{mime[(d / name).suffix]};base64," + base64.b64encode((d / name).read_bytes()).decode()
    for k in ("person", "background", "maps", "poster"):
        m[k] = uri(meta[k])
    if meta.get("eye_tex"):
        m["eye_tex"] = {**meta["eye_tex"], "file": uri(meta["eye_tex"]["file"])}
    if meta.get("keys"):     # several key models: the rest pose is one of them, do not pack it twice
        m["keys"] = [{**k, **{f: uri(k[f]) for f in ("person", "background", "maps")},
                      **({"eye_tex": {**k["eye_tex"], "file": uri(k["eye_tex"]["file"])}} if k.get("eye_tex") else {})} for k in meta["keys"]]
        for f in ("person", "background", "maps"):
            m[f] = ""
    js = (WEB / "looking-portrait-3d.js").read_text(encoding="utf-8")
    esc = lambda s: str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(meta["name"])} – Looking Portrait 3D</title>
<style>html,body{{margin:0;min-height:100%;background:#111}}body{{display:grid;place-items:center;min-height:100vh}}
looking-portrait-3d{{width:min(100vw,calc(100vh*{meta["width"]}/{meta["height"]}))}}</style></head>
<body>
<looking-portrait-3d id="p" alt="{esc(meta.get("alt", ""))}"></looking-portrait-3d>
<script>{js.replace("</script", "<\\/script")}</script>
<script>document.getElementById("p").data = {json.dumps(m).replace("</", "<\\/")};</script>
</body></html>
"""


def write_pages(d: Path, meta: dict):
    """Demo page + the player script next to the files, so the folder works on its own."""
    storage.ensure(d)
    shutil.copyfile(WEB / "looking-portrait-3d.js", d / "looking-portrait-3d.js")
    esc = lambda s: str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    (d / "index.html").write_text(PAGE.format(name=esc(meta["name"]), alt=esc(meta.get("alt", "")), w=meta["width"], h=meta["height"]), encoding="utf-8")
    (d / "standalone.html").write_text(standalone(d, meta), encoding="utf-8")
    (d / "LIESMICH.txt").write_text(README.format(name=meta["name"], tools=", ".join(meta.get("made", {}).get("tools", []))), encoding="utf-8")


def clean_player(data: dict) -> dict:
    out = {}
    for k, (lo, hi) in PLAYER_KEYS.items():
        if k in data:
            try:
                out[k] = round(min(hi, max(lo, float(data[k]))), 3)
            except (TypeError, ValueError):
                pass
    if data.get("mode") in ("follow", "orbit"):
        out["mode"] = data["mode"]
    return out


class Api3D:
    def __init__(self, space: Path, builder=None):
        self.root = space / "dist3d"
        self.fotos = space / "fotos"
        self.builder = builder          # tests pass a fake one (no AI models needed)

    def dir(self, name) -> Path | None:
        if not NAME.match(name or ""):
            return None
        d = self.root / name
        if not (d / "head3d.json").is_file():
            return None
        storage.ensure(d)  # files that live only in the bucket come back
        return d

    def meta(self, d: Path) -> dict:
        return json.loads((d / "head3d.json").read_text(encoding="utf-8"))

    def list(self) -> list:
        if not self.root.is_dir():
            return []
        out = []
        for p in sorted(self.root.glob("*/head3d.json")):
            if NAME.match(p.parent.name):
                try:
                    out.append(self.meta(p.parent))
                except (OSError, ValueError):
                    pass
        return out

    def photos(self) -> list:
        """Photos already uploaded for normal heads: they can be made 3D with one click."""
        if not self.fotos.is_dir():
            return []
        return sorted({p.stem for p in self.fotos.iterdir()
                       if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and not p.stem.endswith(("-mask7x7", "-mask"))
                       and NAME.match(p.stem)})

    # ---- routes (h = the request handler of edit.py)
    def get(self, h, path) -> bool:
        if path == "/api/3d":
            jobs = {k[1]: v for k, v in JOBS.items() if k[0] == str(self.root)}
            h.json({"heads": self.list(), "photos": self.photos(), "jobs": jobs})
        elif path.startswith("/dist3d/"):
            h.file(self.root, path[8:]) if self.root.is_dir() else h.send(404, "nicht gefunden")
        elif (m := re.match(r"^/api/3d/([^/]+)/zip$", path)) and (d := self.dir(m[1])):
            h.send(200, self.zip(d, m[1]), "application/zip", {"Content-Disposition": f'attachment; filename="{m[1]}-3d.zip"'})
        else:
            return False
        return True

    def post(self, h, path) -> bool:
        if path == "/api/3d":
            self.new(h)
        elif path == "/api/3d/clip":
            self.clip(h)
        elif (m := re.match(r"^/api/3d/([^/]+)/player$", path)) and (d := self.dir(m[1])):
            try:
                data = json.loads(h.body() or b"{}")
            except ValueError:
                return h.send(400, "kein JSON") or True
            meta = self.meta(d)
            meta["player"] = {**meta.get("player", {}), **clean_player(data if isinstance(data, dict) else {})}
            if isinstance(data, dict) and isinstance(data.get("alt"), str):
                meta["alt"] = data["alt"][:300]
            (d / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            write_pages(d, meta)
            h.json(meta)
        else:
            return False
        return True

    def delete(self, h, path) -> bool:
        if (m := re.match(r"^/api/3d/([^/]+)$", path)) and (d := self.dir(m[1])):
            shutil.rmtree(d)
            h.json({"ok": True})
            return True
        return False

    def new(self, h):
        """New 3D head. Body = the photo, or ?photo=<name> for a photo that is already uploaded. ?name= the new name."""
        q = parse_qs(urlparse(h.path).query)
        name = re.sub(r"[^a-z0-9-]+", "-", (q.get("name", [""])[0]).lower()).strip("-")[:60]
        if not NAME.match(name):
            return h.send(400, "Name fehlt: nur Buchstaben, Zahlen und - erlaubt.")
        if q.get("video", [""])[0] == "1":
            return self.new_keys(h, name, q.get("alt", [""])[0][:300])
        JOBS.pop((str(self.root), name), None)
        try:
            img = h.body()
        except ValueError:
            return h.send(413, "Foto zu gross (max. 60 MB).")
        d = self.root / name
        if img:
            ext = next((e for sig, e in PHOTO_TYPES.items() if img.startswith(sig)), None)
            if not ext or (ext == ".webp" and img[8:12] != b"WEBP"):
                return h.send(400, "Bitte ein JPG, PNG oder WebP hochladen.")
            d.mkdir(parents=True, exist_ok=True)
            for old in d.glob("foto.*"):
                old.unlink()
            photo = d / ("foto" + ext)
            photo.write_bytes(img)
        else:
            src = q.get("photo", [""])[0]
            found = [p for p in self.fotos.glob(src + ".*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")] if NAME.match(src) else []
            if not found:
                return h.send(400, "Foto fehlt.")
            photo = found[0]
            storage.ensure(photo)
        try:
            with BUILD:
                if self.builder:
                    meta = self.builder(photo, d, name)
                else:
                    from . import head3d
                    meta = head3d.build(photo, d, name, log=lambda *_: None)
            alt = q.get("alt", [""])[0][:300]
            if alt:
                meta["alt"] = alt
                (d / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            write_pages(d, meta)
        except Exception as e:  # NoFaceError and friends: say it in plain words, leave no half folder
            if not (d / "head3d.json").is_file():
                shutil.rmtree(d, ignore_errors=True)
            return h.send(422, str(e) or "Das hat nicht geklappt.")
        h.json(meta)

    def clip(self, h):
        """Upload one video clip for key models. ?name=<head> &part=0…3. Body = mp4/mov/webm."""
        q = parse_qs(urlparse(h.path).query)
        name = q.get("name", [""])[0]
        part = q.get("part", ["0"])[0]
        if not NAME.match(name) or part not in [str(i) for i in range(MAX_CLIPS)]:
            return h.send(400, "Name oder Teil fehlt.")
        try:
            data = h.body()
        except ValueError:
            return h.send(413, "Video zu gross (max. 60 MB).")
        if not (data[4:8] == VIDEO_SIGS[0] or data.startswith(VIDEO_SIGS[1])):
            return h.send(400, "Bitte ein MP4, MOV oder WebM hochladen.")
        d = self.root / ".clips" / name
        d.mkdir(parents=True, exist_ok=True)
        if part == "0":
            for old in d.iterdir():
                old.unlink()
        (d / f"{part}.mp4").write_bytes(data)
        h.json({"ok": True})

    def new_keys(self, h, name: str, alt: str):
        """Key models from the uploaded clips. Takes about a minute, so it runs in the background; /api/3d shows the state."""
        clips = sorted((self.root / ".clips" / name).glob("*.mp4")) if (self.root / ".clips" / name).is_dir() else []
        if not clips:
            return h.send(400, "Video fehlt.")
        key, d = (str(self.root), name), self.root / name
        if JOBS.get(key, {}).get("state") == "building":
            return h.send(409, "Dieses Modell wird schon gebaut.")
        JOBS[key] = {"state": "building", "msg": "Wartet …"}

        def run():
            try:
                with BUILD:
                    say = lambda *a: JOBS[key].update(msg=" ".join(str(x) for x in a))
                    if self.builder:
                        meta = self.builder(clips, d, name, log=say)
                    else:
                        from . import head3d
                        meta = head3d.build_keys(clips, d, name, log=say)
                if alt:
                    meta["alt"] = alt
                    (d / "head3d.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
                write_pages(d, meta)
                JOBS.pop(key, None)
            except Exception as e:
                JOBS[key] = {"state": "error", "msg": str(e) or "Das hat nicht geklappt."}
            finally:
                shutil.rmtree(self.root / ".clips" / name, ignore_errors=True)

        threading.Thread(target=run, daemon=True).start()
        h.json({"building": True})

    def zip(self, d: Path, name: str) -> bytes:
        write_pages(d, self.meta(d))    # older exports get the newest script
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            for f in sorted(d.iterdir()):
                if f.is_file() and not f.name.startswith((".", "foto.")):
                    z.write(f, f"{name}/{f.name}")
        return buf.getvalue()
