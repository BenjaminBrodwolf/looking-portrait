#!/usr/bin/env python3
"""Test of the S3 storage (lookingportrait/storage.py): upload, free the disk (marker), bring back, move, copy,
delete, new server, and the real edit.py handler serving a head whose pictures are only in the bucket.
Uses a pretend S3 on this computer (moto) with the real boto3. No AI models needed.

    pip install boto3 "moto[s3,server]" opencv-python-headless pillow
    python tools/test_storage.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import edit  # noqa: E402
from lookingportrait import storage  # noqa: E402
from lookingportrait.accounts import Accounts, Mail  # noqa: E402
from lookingportrait.jobs import Jobs  # noqa: E402
from test_accounts import PW, Client, check  # noqa: E402
import test_accounts  # noqa: E402

BUCKET = "lp-test"


def blob(n: int, seed: int) -> bytes:
    import random
    return random.Random(seed).randbytes(n)


def picture(seed: int, side=256) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.frombytes("RGB", (side, side), blob(side * side * 3, seed)).save(buf, "WEBP", lossless=True)
    return buf.getvalue()


def make_head(dist: Path, name: str, fotos: Path) -> dict:
    d = dist / name
    d.mkdir(parents=True)
    fotos.mkdir(parents=True, exist_ok=True)
    photo = fotos / f"{name}.jpg"
    photo.write_bytes(b"\xff\xd8\xff" + blob(40_000, 1))
    files = {f"{name}.webp": picture(2, 384), f"{name}-poster.webp": picture(3), f"{name}-mask.png": b"\x89PNG" + blob(30_000, 4)}
    for f, raw in files.items():
        (d / f).write_bytes(raw)
    man = {"name": name, "sprite": f"{name}.webp", "poster": f"{name}-poster.webp", "mask": f"{name}-mask.png", "grid": 3,
           "width": 128, "height": 128, "frame": [128, 128], "eye": [0.5, 0.4], "ratio": [1, 1], "patch": [0.25, 0.25, 0.5, 0.5], "alt": "Test", "settings": {"photo": str(photo)}}
    (d / "manifest.json").write_text(json.dumps(man))
    return files


def old(*paths, days=30):
    """Make files look like nobody touched them for a month."""
    t = time.time() - days * 86400
    for p in paths:
        for f in ([p] if p.is_file() else [x for x in p.rglob("*") if x.is_file()]):
            os.utime(f, (t, t))


def keys(client) -> set:
    return {o["Key"] for o in client.list_objects_v2(Bucket=BUCKET).get("Contents", [])}


def get(c: Client, path: str):
    try:
        with c.op.open(urllib.request.Request(c.base + path)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def main():
    import logging
    from moto.server import ThreadedMotoServer
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    moto = ThreadedMotoServer(port=0, verbose=False)
    moto.start()
    host, port = moto.get_host_and_port()
    env = {"S3_ENDPOINT": f"http://{host}:{port}", "S3_BUCKET": BUCKET, "S3_ACCESS_KEY": "test", "S3_SECRET_KEY": "test",
           "S3_KEEP_DAYS": "14", "S3_MIN_KB": "16"}
    client = storage.client_from_env(env)
    client.create_bucket(Bucket=BUCKET)

    tmp = Path(tempfile.mkdtemp())
    data = tmp / "data"
    check(storage.STORE.on is False and storage.ensure(tmp / "nix") is True, "ohne S3-Werte: aus, alles bleibt auf der Platte")
    check(storage.from_env(data, {"S3_BUCKET": "x"}) is None, "unvollständige Werte: aus")

    # ---- files of the admin and of one account, and things that must stay on the server
    files = make_head(data / "dist", "kopf", data / "fotos")
    user = data / "users" / "0123456789ab"
    ufiles = make_head(user / "dist", "anna", user / "fotos")
    (user / "driver" / "videos").mkdir(parents=True)
    video = user / "driver" / "videos" / "clip.mp4"
    video.write_bytes(blob(300_000, 9))
    (data / ".accounts.json").write_text("{}")
    (data / ".support.json").write_text("{}")
    (data / "work" / "kopf").mkdir(parents=True)
    (data / "work" / "kopf" / "0_0.png").write_bytes(blob(50_000, 5))
    (data / "dist" / "kopf" / ".cache.bin").write_bytes(blob(20_000, 6))
    old(data)

    s = storage.from_env(data, env)
    s.settle_s = 0
    r = s.sync(evict=False)
    ks = keys(client)
    check(r["error"] is None and r["uploaded"] == 11, f"erster Sync lädt alle 11 Kundendateien hoch ({r['uploaded']})")
    check("dist/kopf/kopf.webp" in ks and "fotos/kopf.jpg" in ks and "users/0123456789ab/driver/videos/clip.mp4" in ks,
          "Schlüssel = Pfad unter dem Daten-Ordner")
    check(not any(k.startswith(("work/", ".")) or "/." in k for k in ks), "Konten, Chat, Rechen-Cache und Punkt-Dateien bleiben auf dem Server")
    check(s.sync(evict=False)["uploaded"] == 0, "zweiter Sync: nichts zu tun")

    # ---- free the disk
    sprite = data / "dist" / "kopf" / "kopf.webp"
    mt = sprite.stat().st_mtime_ns
    r = s.sync()
    check(r["freed"] == 9, f"alte grosse Dateien sind nur noch im Bucket ({r['freed']})")
    check(storage.read_marker(sprite) and sprite.stat().st_size < 600 and sprite.stat().st_mtime_ns == mt, "auf der Platte: kleine Notiz, gleiche Zeit")
    check(storage.size(sprite) == len(files["kopf.webp"]), "die Notiz kennt die echte Grösse")
    check(json.loads((data / "dist" / "kopf" / "manifest.json").read_text())["name"] == "kopf", "kleine Dateien (manifest.json) bleiben echt")
    st = s.status()
    check(st["only_in_bucket"] == 9 and st["freed_bytes"] > 400_000, "Status zählt, was frei wurde")

    # ---- bring back
    check(s.ensure(sprite) and sprite.read_bytes() == files["kopf.webp"] and sprite.stat().st_mtime_ns == mt, "ensure: echte Datei zurück, gleiche Zeit")
    check(s.sync()["freed"] == 0 and not storage.read_marker(sprite), "gerade benutzt: bleibt auf der Platte")
    check(s.ensure(data / "dist" / "kopf") and (data / "dist" / "kopf" / "kopf-poster.webp").read_bytes() == files["kopf-poster.webp"],
          "ensure auf einen Ordner holt alle Dateien")

    # ---- a job: its files come back before it starts
    anna = user / "dist" / "anna"
    check(storage.read_marker(user / "fotos" / "anna.jpg") and storage.read_marker(anna / "anna.webp"), "Annas Dateien sind nur im Bucket")
    s.ensure_args(["--from", str(anna / "manifest.json"), "--preview", "--out", str(user / "dist")])
    check(not storage.read_marker(user / "fotos" / "anna.jpg") and (anna / "anna.webp").read_bytes() == ufiles["anna.webp"],
          "vor dem Rechnen: Foto und Kopf sind echt")
    check(storage.read_marker(video), "anderes bleibt im Bucket")

    # ---- rename, copy, delete with markers
    old(anna, user / "fotos")
    with s.lock:
        for e in s.index.values():
            e["used"] = 0
    s.sync()
    check(storage.read_marker(anna / "anna.webp") and storage.read_marker(sprite), "wieder frei gemacht")
    anna.rename(user / "dist" / "berta")
    berta = user / "dist" / "berta"
    shutil.copy2(berta / "anna.webp", berta / "kopie.webp")
    video.unlink()
    s.sync()
    ks = keys(client)
    check("users/0123456789ab/dist/berta/anna.webp" in ks and "users/0123456789ab/dist/berta/kopie.webp" in ks, "umbenannt und kopiert: Objekte folgen")
    check("users/0123456789ab/dist/anna/anna.webp" in ks and "users/0123456789ab/driver/videos/clip.mp4" in ks, "gelöscht wird erst beim zweiten Sync")
    s.sync()
    ks = keys(client)
    check(not any(k.startswith("users/0123456789ab/dist/anna/") for k in ks) and "users/0123456789ab/driver/videos/clip.mp4" not in ks,
          "zweiter Sync: alte Objekte und gelöschtes Video sind weg")
    check(s.ensure(berta) and (berta / "anna.webp").read_bytes() == ufiles["anna.webp"] == (berta / "kopie.webp").read_bytes(),
          "umbenannter Kopf und Kopie kommen richtig zurück")

    # ---- a changed file is uploaded again
    (berta / "anna.webp").write_bytes(picture(77))
    old(berta / "anna.webp", days=1)
    check(s.sync()["uploaded"] == 1, "geänderte Datei wird neu hochgeladen")
    body = client.get_object(Bucket=BUCKET, Key="users/0123456789ab/dist/berta/anna.webp")["Body"].read()
    check(body == picture(77), "im Bucket liegt die neue Fassung")

    # ---- an empty disk must never empty the bucket
    n = len(keys(client))
    hidden = tmp / "weg"
    data.rename(hidden)
    data.mkdir()
    s.sync(), s.sync(), s.sync()
    check(len(keys(client)) == n, "leerer Daten-Ordner (Platte nicht da): im Bucket wird nichts gelöscht")
    shutil.rmtree(data)
    hidden.rename(data)
    s.index = s._load()

    # ---- the real editor: a head whose pictures are only in the bucket
    with s.lock:
        for e in s.index.values():
            e["used"] = 0
    old(data / "dist", data / "fotos")
    s.sync()
    check(storage.read_marker(sprite) and storage.read_marker(data / "fotos" / "kopf.jpg"), "Kopf «kopf» ist nur im Bucket")
    storage.STORE = s
    auth = edit.Auth(PW, data / ".editor-secret")
    edit.ACCOUNTS = Accounts(data, auth.secret, Mail())
    edit.PUBLIC_URL = ""
    started = []
    edit.JOBS = Jobs(None, None, before_run=lambda t: (s.ensure_args(t.args), started.append(t.name)))
    edit.JOBS._run_real, edit.JOBS._run = edit.JOBS._run, lambda t: (edit.JOBS.before_run(t), edit.JOBS._end(t, 0))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), edit.make_handler(data, auth))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ben = Client(f"http://127.0.0.1:{srv.server_port}")
    check(ben.req("POST", "/login", form={"password": PW})[0] == 303, "Admin-Login")
    check(ben.json("GET", "/api/heads")[1] == ["kopf"], "Liste zeigt den Kopf")
    code, raw = get(ben, "/dist/kopf/kopf.webp")
    check(code == 200 and raw == files["kopf.webp"], "Bild im Editor: kommt echt aus dem Bucket")
    check(not storage.read_marker(sprite), "und liegt wieder auf der Platte")
    info = ben.json("GET", "/api/info")[1]
    check(info["s3"]["on"] and info["s3"]["bucket"] == BUCKET, "Admin sieht den S3-Status")

    # share link, ZIP and render with a head that was freed again
    code, d = ben.json("POST", "/api/heads/kopf/share")
    pub = d["url"][len(ben.base):]

    def free():
        with s.lock:
            for e in s.index.values():
                e["used"] = 0
        s.sync()
        return storage.read_marker(sprite)

    check(free(), "wieder frei gemacht")
    anon = Client(ben.base)
    code, raw = get(anon, pub + "kopf.webp")
    check(code == 200 and raw == files["kopf.webp"], "Demo-Link ohne Login: Bild kommt echt")
    fr = free()
    code, raw = get(anon, pub + "vorschau.jpg")
    check(fr and code == 200 and raw[:3] == b"\xff\xd8\xff", "Demo-Link: Vorschaubild geht")
    free()
    code, raw = get(ben, "/api/heads/kopf/zip")
    z = zipfile.ZipFile(io.BytesIO(raw))
    check(code == 200 and z.read("kopf/kopf.webp") == files["kopf.webp"] and z.read("kopf/kopf-mask.png") == files["kopf-mask.png"],
          "ZIP enthält die echten Bilder")
    free()
    check(storage.read_marker(data / "fotos" / "kopf.jpg"), "Foto ist nur im Bucket")
    code, d = ben.json("POST", "/api/heads/kopf/render", {"preview": True})
    check(code == 200 and (data / "fotos" / "kopf.jpg").read_bytes()[:3] == b"\xff\xd8\xff" and started, "Neu rechnen: Foto ist vorher zurück")
    free()
    code, d = ben.json("POST", "/api/heads/kopf/variant", {"name": "kopf-neu"})
    check(code == 200 and (data / "dist" / "kopf-neu" / "kopf.webp").read_bytes() == files["kopf.webp"], "Variante: Kopie hat echte Bilder")
    free()
    check(ben.json("POST", "/api/heads/kopf/rename", {"to": "kopf-alt"})[0] == 200, "Umbenennen geht")
    check(get(anon, pub + "kopf.webp")[1] == files["kopf.webp"], "Demo-Link geht nach dem Umbenennen")

    # a download that fails: an honest error, the marker stays
    free()
    alt = data / "dist" / "kopf-alt" / "kopf.webp"
    check(storage.read_marker(alt), "umbenannter Kopf wieder frei gemacht")
    client.delete_object(Bucket=BUCKET, Key="dist/kopf-alt/kopf.webp")
    check(get(ben, "/dist/kopf-alt/kopf.webp")[0] == 503 and storage.read_marker(alt), "Bucket-Fehler: 503, die Notiz bleibt")
    client.put_object(Bucket=BUCKET, Key="dist/kopf-alt/kopf.webp", Body=files["kopf.webp"])
    check(get(ben, "/dist/kopf-alt/kopf.webp")[1] == files["kopf.webp"], "danach geht es wieder")
    srv.shutdown()

    # ---- new server: empty disk, everything comes from the bucket
    s.sync(), s.sync()
    new = tmp / "neu"
    new.mkdir()
    s2 = storage.from_env(new, env)
    s2.settle_s = 0
    n = s2.pull()
    check(n == len(keys(client)) and json.loads((new / "dist" / "kopf-alt" / "manifest.json").read_text())["name"] == "kopf-alt",
          f"neuer Server: {n} Dateien eingetragen, manifest.json ist echt")
    check(storage.read_marker(new / "dist" / "kopf-alt" / "kopf.webp") and s2.ensure(new / "dist" / "kopf-alt")
          and (new / "dist" / "kopf-alt" / "kopf.webp").read_bytes() == files["kopf.webp"], "grosse Dateien kommen bei Bedarf")
    ok, bad = s2.restore_all()
    check(bad == 0 and not any(storage.read_marker(p) for p, _ in s2.files()), f"restore: alles zurück auf der Platte ({ok})")
    check(len(keys(client)) == n, "dabei wurde im Bucket nichts gelöscht")

    moto.stop()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{test_accounts.ok_count} Prüfungen ok")


if __name__ == "__main__":
    main()
