"""
Customer files in an S3 bucket (Infomaniak Object Storage or any S3), so the server disk stays small.

How it works (the rest of the editor keeps using normal files):
- Every file under dist/, dist3d/, fotos/ and driver/ (of the admin and of each account in users/<id>/) is copied
  to the bucket. Key = the path below the data folder. A background thread does that every few minutes.
- A big file nobody used for S3_KEEP_DAYS days is replaced on the disk by a tiny note (a "marker": where the
  file is in the bucket, its size and time). The disk space is free again.
- Before the editor reads a file it calls ensure(path): a marker is swapped back for the real file (download).
- Markers can be moved, copied, renamed and deleted like files. The next sync copies or deletes the object in the
  bucket to match. A file deleted on the disk is deleted in the bucket after two syncs.
- Account data, the support chat and the render cache (work/) stay on the server.

Switched on with the environment values S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY
(optional: S3_REGION, S3_PREFIX, S3_KEEP_DAYS = 14, S3_SYNC_MIN = 5, S3_MIN_KB = 256). Without them nothing changes:
all files stay on the disk.

By hand (same environment values):
    python -m lookingportrait.storage status  --data /data
    python -m lookingportrait.storage sync    --data /data      # upload now, free old files
    python -m lookingportrait.storage restore --data /data      # bring every file back to the disk
    python -m lookingportrait.storage pull    --data /data      # new server: markers for all files in the bucket
"""
import json
import os
import threading
import time
from pathlib import Path

MAGIC = b"LPS3\x00"
MARKER_MAX = 600                      # a marker is never bigger than this (bytes)
ROOTS = ("dist", "dist3d", "fotos", "driver")
SKIP_DIRS = {".clips"}                # uploads in progress
TMP = ".s3tmp"
INDEX = ".s3-index.json"


def read_marker(p) -> dict | None:
    """The note of a file that lives only in the bucket ({"key", "size", "mtime_ns"}), None for a normal file."""
    try:
        if os.path.getsize(p) > MARKER_MAX:
            return None
        with open(p, "rb") as f:
            raw = f.read(MARKER_MAX + 1)
        if not raw.startswith(MAGIC):
            return None
        m = json.loads(raw[len(MAGIC):])
        return m if isinstance(m, dict) and "key" in m else None
    except (OSError, ValueError):
        return None


def size(p) -> int:
    """Size of the real file, also when only a marker is on the disk."""
    m = read_marker(p)
    return int(m["size"]) if m else os.path.getsize(p)


class Store:
    def __init__(self, data: Path, client, bucket: str, prefix: str = "", keep_days: float = 14,
                 min_bytes: int = 256 * 1024, settle_s: float = 20, log=None):
        self.data = Path(data).resolve()
        self.client, self.bucket = client, bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
        self.keep_s, self.min_bytes, self.settle_s = keep_days * 86400, min_bytes, settle_s
        self.log = log or (lambda *a: print("S3:", *a, flush=True))
        self.lock = threading.RLock()          # the index
        self.sync_lock = threading.Lock()      # one sync at a time
        self.path_locks: dict[str, threading.Lock] = {}
        self.index_path = self.data / INDEX
        self.index: dict[str, dict] = self._load()
        self.wake = threading.Event()
        self.last = {"at": None, "error": None, "uploaded": 0, "freed": 0, "deleted": 0, "seconds": 0}

    on = True

    # ---- index (only a cache: the files and markers on the disk are the truth)
    def _load(self) -> dict:
        try:
            d = json.loads(self.index_path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        with self.lock:
            raw = json.dumps(self.index, separators=(",", ":"))
        tmp = self.index_path.with_name(INDEX + ".tmp")
        tmp.write_text(raw, encoding="utf-8")
        os.replace(tmp, self.index_path)

    def rel(self, p) -> str | None:
        """Path below the data folder if this is a file the bucket keeps, else None."""
        try:
            parts = Path(os.path.abspath(p)).relative_to(self.data).parts
        except ValueError:
            return None
        top = parts[2:] if len(parts) > 2 and parts[0] == "users" else parts
        if not top or top[0] not in ROOTS:
            return None
        return "/".join(parts)

    def key(self, rel: str) -> str:
        return self.prefix + rel

    def files(self):
        """Every file the bucket keeps: (path, rel)."""
        spaces = [self.data] + (sorted(p for p in (self.data / "users").iterdir() if p.is_dir())
                                if (self.data / "users").is_dir() else [])
        for space in spaces:
            for root in ROOTS:
                for dirpath, dirs, names in os.walk(space / root):
                    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                    for n in names:
                        if n.startswith(".") or n.endswith((TMP, ".part", ".tmp")):
                            continue  # caches and uploads in progress
                        p = Path(dirpath) / n
                        if p.is_file() and not p.is_symlink():
                            yield p, p.relative_to(self.data).as_posix()

    # ---- markers
    def _write_marker(self, p: Path, key: str, size_: int, mtime_ns: int):
        tmp = p.with_name("." + p.name + TMP)
        tmp.write_bytes(MAGIC + json.dumps({"key": key, "size": size_, "mtime_ns": mtime_ns}).encode())
        os.utime(tmp, ns=(mtime_ns, mtime_ns))  # listings sort by time: keep it
        os.replace(tmp, p)

    def _path_lock(self, rel: str) -> threading.Lock:
        with self.lock:
            return self.path_locks.setdefault(rel, threading.Lock())

    def _restore(self, p: Path, rel: str | None) -> bool:
        lock = self._path_lock(rel or str(p))
        with lock:
            m = read_marker(p)
            if not m:
                return True  # another request was faster
            tmp = p.with_name("." + p.name + TMP)
            try:
                self.client.download_file(self.bucket, m["key"], str(tmp))
                if tmp.stat().st_size != int(m["size"]):
                    raise OSError(f"falsche Grösse ({tmp.stat().st_size} statt {m['size']})")
                os.utime(tmp, ns=(int(m["mtime_ns"]), int(m["mtime_ns"])))
                os.replace(tmp, p)
            except Exception as e:  # noqa: BLE001 - network, rights, disk full: the marker stays, try again later
                tmp.unlink(missing_ok=True)
                self.log(f"holen von {m['key']} ging nicht: {e}")
                return False
            if rel:
                with self.lock:
                    self.index[rel] = {"size": int(m["size"]), "mtime_ns": int(m["mtime_ns"]), "state": "local",
                                       "used": time.time()}
            return True

    def ensure(self, p) -> bool:
        """
        Call before reading: brings the real file back when only its marker is on the disk. p = a file or a folder
        (then all files in it). Remembers that the file was used, so it stays on the disk. False = a download failed.
        """
        p, ok, now = Path(p), True, time.time()
        try:
            if p.is_dir():
                todo = [Path(d) / n for d, _, names in os.walk(p) for n in names if not n.endswith(TMP)]
            elif p.is_file():
                todo = [p]
            else:
                return True
        except OSError:
            return True
        for f in todo:
            rel = self.rel(f)
            if rel:
                with self.lock:
                    if rel in self.index:
                        self.index[rel]["used"] = now
            if read_marker(f):
                ok = self._restore(f, rel) and ok
        return ok

    def ensure_args(self, args):
        """Before a render job starts: the files its command line names (photo, video, mask, manifest) must be real."""
        for a in args:
            try:
                p = Path(a)
                if not p.is_absolute() or self.data not in p.parents:
                    continue
                if p.name == "manifest.json" and p.is_file():
                    self.ensure(p.parent)  # the head: mask, old pictures
                    photo = (json.loads(p.read_text(encoding="utf-8")).get("settings") or {}).get("photo")
                    if photo:
                        self.ensure(photo)
                elif p.is_file():
                    self.ensure(p)
            except (OSError, ValueError, TypeError):
                pass

    # ---- sync
    def sync(self, evict: bool = True) -> dict:
        """Upload new and changed files, follow moved markers, delete what is gone, free old files. One at a time."""
        if not self.sync_lock.acquire(blocking=False):
            return self.last
        t0, up, freed, gone_n, err = time.time(), 0, 0, 0, None
        try:
            seen = set()
            for p, rel in self.files():
                seen.add(rel)
                try:
                    up += self._sync_file(p, rel)
                except Exception as e:  # noqa: BLE001 - one bad file must not stop the rest
                    err = f"{rel}: {e}"
                    self.log(err)
            gone_n = self._drop_gone(seen)
            if evict:
                freed = self._evict()
            self._save()
        except Exception as e:  # noqa: BLE001
            err = str(e)
            self.log("Sync-Fehler:", e)
        finally:
            self.last = {"at": time.time(), "error": err, "uploaded": up, "freed": freed, "deleted": gone_n,
                         "seconds": round(time.time() - t0, 1)}
            self.sync_lock.release()
        if up or freed or gone_n:
            self.log(f"{up} hochgeladen, {gone_n} gelöscht, {freed} auf der Platte frei gemacht ({self.last['seconds']} s)")
        return self.last

    def _sync_file(self, p: Path, rel: str) -> int:
        key = self.key(rel)
        m = read_marker(p)
        with self.lock:
            e = self.index.get(rel)
        if m:  # only in the bucket; a moved or copied marker gets its own object
            if m["key"] != key:
                self.client.copy({"Bucket": self.bucket, "Key": m["key"]}, self.bucket, key)
                self._write_marker(p, key, int(m["size"]), int(m["mtime_ns"]))
            with self.lock:
                self.index[rel] = {"size": int(m["size"]), "mtime_ns": int(m["mtime_ns"]), "state": "evicted",
                                   "used": (e or {}).get("used") or int(m["mtime_ns"]) / 1e9}
            return 0
        st = p.stat()
        if e and e.get("state") == "local" and e["size"] == st.st_size and e["mtime_ns"] == st.st_mtime_ns:
            e.pop("gone", None)
            return 0
        if time.time() - st.st_mtime < self.settle_s:
            return 0  # still being written: next time
        self.client.upload_file(str(p), self.bucket, key)
        st2 = p.stat()
        if (st2.st_size, st2.st_mtime_ns) != (st.st_size, st.st_mtime_ns) or read_marker(p):
            return 0  # changed while uploading: next time
        with self.lock:
            self.index[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "state": "local",
                               "used": max((e or {}).get("used") or 0, st.st_mtime)}
        return 1

    def _drop_gone(self, seen: set) -> int:
        """Files deleted on the disk: delete in the bucket, but only when they are missing in two syncs in a row."""
        with self.lock:
            missing = [r for r in self.index if r not in seen]
        if not missing:
            return 0
        if not seen:  # the data folder looks empty (disk not mounted?): never empty the bucket because of that
            self.log(f"keine Dateien auf der Platte gefunden, {len(missing)} bleiben im Bucket")
            return 0
        n = 0
        for rel in missing:
            with self.lock:
                e = self.index.get(rel)
                if not e:
                    continue
                e["gone"] = e.get("gone", 0) + 1
                if e["gone"] < 2:
                    continue
            if (self.data / rel).exists():
                continue
            self.client.delete_object(Bucket=self.bucket, Key=self.key(rel))
            with self.lock:
                self.index.pop(rel, None)
            n += 1
        return n

    def _evict(self) -> int:
        now, n = time.time(), 0
        with self.lock:
            old = [(r, dict(e)) for r, e in self.index.items()
                   if e.get("state") == "local" and e["size"] >= self.min_bytes and now - e.get("used", now) > self.keep_s]
        for rel, e in old:
            p = self.data / rel
            try:
                if self.client.head_object(Bucket=self.bucket, Key=self.key(rel))["ContentLength"] != e["size"]:
                    continue  # the bucket does not have this version: keep the file
                with self._path_lock(rel), self.lock:
                    st, cur = p.stat(), self.index.get(rel) or {}
                    if (st.st_size, st.st_mtime_ns) != (e["size"], e["mtime_ns"]) or cur.get("used", 0) != e.get("used", 0):
                        continue  # changed or used in the meantime
                    self._write_marker(p, self.key(rel), e["size"], e["mtime_ns"])
                    cur["state"] = "evicted"
                n += 1
            except Exception as ex:  # noqa: BLE001
                self.log(f"frei machen von {rel} ging nicht: {ex}")
        return n

    def loop(self, every_s: float):
        while True:
            self.sync()
            self.wake.wait(every_s)
            self.wake.clear()
            time.sleep(min(self.settle_s, 30))  # let a job that just ended finish writing

    def start(self, every_s: float = 300):
        threading.Thread(target=self.loop, args=(every_s,), daemon=True).start()

    def kick(self):
        """Sync soon (a job ended, new files are there)."""
        self.wake.set()

    # ---- by hand
    def restore_all(self) -> tuple[int, int]:
        ok = bad = 0
        for p, rel in self.files():
            if read_marker(p):
                if self._restore(p, rel):
                    ok += 1
                else:
                    bad += 1
        self._save()
        return ok, bad

    def pull(self) -> int:
        """A new, empty server: write a marker for every object in the bucket that is not on the disk."""
        n, token = 0, None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": self.prefix, **({"ContinuationToken": token} if token else {})}
            r = self.client.list_objects_v2(**kw)
            for o in r.get("Contents", []):
                rel = o["Key"][len(self.prefix):]
                p = self.data / rel
                if p.exists() or self.rel(p) is None:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                self._write_marker(p, o["Key"], o["Size"], int(o["LastModified"].timestamp() * 1e9))
                if o["Size"] < self.min_bytes:
                    self._restore(p, rel)  # small files (manifest.json …) must be real: the editor lists heads by them
                n += 1
            token = r.get("NextContinuationToken")
            if not token:
                break
        self.sync(evict=False)
        return n

    def status(self) -> dict:
        with self.lock:
            es = list(self.index.values())
        ev = [e for e in es if e.get("state") == "evicted"]
        return {"on": True, "bucket": self.bucket, "files": len(es), "bytes": sum(e["size"] for e in es),
                "only_in_bucket": len(ev), "freed_bytes": sum(e["size"] for e in ev),
                "keep_days": round(self.keep_s / 86400, 2), "last_sync": self.last}


class Off:
    """No bucket set up: every file stays on the disk."""
    on = False

    def ensure(self, p) -> bool:
        return True

    def ensure_args(self, args):
        pass

    def kick(self):
        pass

    def status(self) -> dict:
        return {"on": False}


STORE = Off()


def ensure(p) -> bool:
    return STORE.ensure(p)


def client_from_env(env=os.environ):
    import boto3
    from botocore.config import Config
    # path style + no extra checksums: what S3-compatible stores (Infomaniak, MinIO …) understand
    cfg = Config(signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 4, "mode": "standard"},
                 connect_timeout=10, read_timeout=120, request_checksum_calculation="when_required",
                 response_checksum_validation="when_required")
    return boto3.client("s3", endpoint_url=env["S3_ENDPOINT"], aws_access_key_id=env["S3_ACCESS_KEY"],
                        aws_secret_access_key=env["S3_SECRET_KEY"], region_name=env.get("S3_REGION") or "us-east-1", config=cfg)


def configured(env=os.environ) -> bool:
    return all(env.get(k) for k in ("S3_ENDPOINT", "S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY"))


def from_env(data: Path, env=os.environ) -> Store | None:
    if not configured(env):
        return None
    return Store(data, client_from_env(env), env["S3_BUCKET"], env.get("S3_PREFIX") or "",
                 keep_days=float(env.get("S3_KEEP_DAYS") or 14), min_bytes=int(float(env.get("S3_MIN_KB") or 256) * 1024))


def init(data: Path, env=os.environ, start: bool = True):
    """Called once by edit.py. Sets STORE; with a bucket it starts the background sync."""
    global STORE
    try:
        s = from_env(data, env)
    except Exception as e:  # noqa: BLE001 - a wrong value must not stop the editor
        print("S3: nicht gestartet:", e, flush=True)
        s = None
    if s:
        try:
            s.client.head_bucket(Bucket=s.bucket)
        except Exception as e:  # noqa: BLE001
            s.log(f"Bucket «{s.bucket}» nicht erreichbar: {e}")
            s.last["error"] = str(e)
        if start:
            s.start(float(env.get("S3_SYNC_MIN") or 5) * 60)
    STORE = s or Off()
    return STORE


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["status", "sync", "restore", "pull"])
    ap.add_argument("--data", type=Path, default=Path(os.environ.get("LP_DATA", ".")))
    a = ap.parse_args()
    s = from_env(a.data.resolve())
    if not s:
        raise SystemExit("S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY und S3_SECRET_KEY fehlen.")
    if a.what == "sync":
        print(json.dumps(s.sync(), indent=1))
    elif a.what == "restore":
        ok, bad = s.restore_all()
        print(f"{ok} Dateien zurück auf der Platte, {bad} Fehler")
    elif a.what == "pull":
        print(f"{s.pull()} Dateien aus dem Bucket eingetragen")
    print(json.dumps(s.status(), indent=1))


if __name__ == "__main__":
    main()
