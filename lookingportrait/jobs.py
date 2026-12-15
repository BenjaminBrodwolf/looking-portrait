"""The editor's job queue (edit.py).

- Server CPU: one job at a time (4 cores; two renders at once would only make both slow). Others wait in line.
- GPU (RunPod): jobs share the GPU pool (driver7x7/gpu.py). Default one GPU: jobs run one after another on it,
  and the start is paid only once. With «GPUs gleichzeitig» > 1, more GPUs are rented and jobs run side by side.
- Waiting and running jobs are noted in a file: after a server restart (e.g. an update) they start again.
  A running CPU job then goes on from its finished frames. A GPU job that was running starts again on a new GPU.
- A GPU job that fails (no GPU to rent, the pod breaks, …) is queued once more on the server CPU by itself:
  slower, but the person gets the result. Its record says "retry", so it does not count as one more job.
"""
import itertools
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .paths import ROOT

NOISE = re.compile(r"^[WIE]\d{4} |warnings\.warn|^INFO:|WARNING: All log messages")
KEEP_DONE = 12  # finished jobs shown in the list


class Task:
    ids = itertools.count(1)

    def __init__(self, name, args, work, script, device, page, head=None, label=None, resumed=False, owner="admin"):
        self.id = f"{int(time.time())}-{next(Task.ids)}"
        self.owner = owner or "admin"  # account id (lookingportrait/accounts.py); "admin" = the password login
        self.name, self.args, self.work, self.script = name, list(args), str(work), script
        self.device, self.page, self.head, self.label = device, page, head, label or name
        self.state = "queued"  # queued, running, done, error, stopped
        self.progress, self.eta, self.phase = 0.0, "", ""
        self.log = [f"$ {Path(script).name} " + " ".join(args)]
        if resumed:
            self.log.append("(Server wurde neu gestartet: rechnet weiter, fertige Bilder bleiben.)")
        self.exit = None
        self.created, self.started, self.finished = time.time(), None, None
        self.proc = None
        self.pod = None
        self.retry = False  # a failed GPU job whose work was queued again on the server

    def add_log(self, line):
        self.log.append(line)
        del self.log[:-200]

    def public(self, log=False):
        o = {"id": self.id, "name": self.name, "label": self.label, "page": self.page, "head": self.head,
             "device": self.device, "state": self.state, "progress": self.progress, "eta": self.eta, "phase": self.phase,
             "exit": self.exit, "created": self.created, "started": self.started, "finished": self.finished,
             "gpu": self.pod["gpu"] if self.pod else None, "owner": self.owner, "retry": self.retry}
        if log:
            o["log"] = "\n".join(self.log[-60:])
        return o

    def note(self):
        return {"name": self.name, "args": self.args, "work": self.work, "script": self.script, "device": self.device,
                "page": self.page, "head": self.head, "label": self.label, "state": self.state, "owner": self.owner}


class Jobs:
    def __init__(self, pool=None, note: Path | None = None, cpu_slots: int = 1, on_end=None, before_run=None):
        self.pool = pool  # driver7x7.gpu.Pool or None
        self.before_run = before_run  # called with (task) just before its program starts: get its files ready
        self.on_end = on_end  # called with (task, seconds, usd) when a job ends: usage per account
        self.note = note
        self.cpu_slots = cpu_slots
        self.lock = threading.RLock()
        self.tasks: list[Task] = []
        self.done_at = None  # time the last job ended (pages reload their result)
        self.gpu_fallback = True  # a failed GPU job is queued again on the server CPU

    # ---- adding and starting
    def add(self, name, args, work, script="generate.py", device="cpu", page="editor", head=None, label=None,
            resumed=False, owner="admin") -> Task:
        t = Task(name, args, work, script, "gpu" if device == "gpu" else "cpu", page, head, label, resumed, owner)
        with self.lock:
            # the same job (same name and place) already waiting: replace it, do not run it twice
            for o in self.tasks:
                if o.state == "queued" and o.name == t.name and o.device == t.device and o.owner == t.owner:
                    o.state, o.finished = "stopped", time.time()
                    o.add_log("(Ersetzt durch einen neueren Auftrag.)")
            self.tasks.append(t)
            self._save()
        self.pump()
        return t

    def on_server(self, t: Task) -> Task | None:
        """The same work as GPU job t, as a job for the server CPU (None: there is no such way)."""
        script = "generate.py" if t.script.endswith("gpu_generate.py") else t.script
        args = list(t.args)
        if "--device" in args[:-1]:
            args[args.index("--device") + 1] = "cpu"
        elif script == t.script:
            return None
        n = Task(t.name, args, t.work, script, "cpu", t.page, t.head, t.label, owner=t.owner)
        n.add_log("(Die GPU ging nicht. Es wird jetzt auf dem Server erstellt. Das dauert länger.)")
        return n

    def busy_with(self, name) -> Task | None:
        with self.lock:
            return next((t for t in self.tasks if t.name == name and t.state in ("queued", "running")), None)

    def pump(self):
        """Start what may start now."""
        with self.lock:
            running_cpu = sum(1 for t in self.tasks if t.state == "running" and t.device == "cpu")
            for t in self.tasks:
                if t.state != "queued":
                    continue
                if t.device == "cpu":
                    if running_cpu >= self.cpu_slots:
                        continue
                    running_cpu += 1
                elif not (self.pool and self.pool.free_slots()) or self._gpu_starting():
                    continue
                t.state, t.started = "running", time.time()
                t.phase = "GPU wird gemietet" if t.device == "gpu" else "startet"
                threading.Thread(target=self._run, args=(t,), daemon=True).start()
            self._save()

    def _gpu_starting(self):
        """A GPU job that is still renting its pod: wait for it, so two jobs do not both rent a new GPU."""
        return any(t.state == "running" and t.device == "gpu" and t.pod is None and t.proc is None for t in self.tasks)

    def _run(self, t: Task):
        env = dict(os.environ, LP_JOB_STARTED=str(t.started), LP_JOB_DEVICE=t.device)
        if t.device == "gpu":
            try:
                t.pod = self.pool.acquire(t.add_log)
            except Exception as e:  # noqa: BLE001
                t.add_log(f"GPU: {e}")
                return self._end(t, 1)
            env["LP_GPU_POD"] = json.dumps({k: t.pod[k] for k in ("id", "token", "url", "gpu")})
            env["LP_JOB_GPU"] = t.pod.get("gpu") or ""
            self.pump()  # another GPU job may start on another free GPU now
        cmd = [sys.executable, "-u", str(ROOT / t.script), *t.args, "--work", t.work]
        if self.before_run:
            try:
                self.before_run(t)
            except Exception as e:  # noqa: BLE001
                t.add_log(f"Dateien vorbereiten: {e}")
        with self.lock:
            if t.state != "running":  # stopped while the GPU was rented
                return self._end(t, None)
            t.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      bufsize=1, env=env)
            t.phase = "rechnet"
        for line in t.proc.stdout:
            line = line.rstrip()
            m = re.search(r"\[(\d+)/(\d+)\]\s*(.*?)\s*~(\d+)s left", line)
            if m:
                t.progress = int(m[1]) / int(m[2])
                s = int(m[4])
                t.eta = f"noch ca. {s // 60} Min." if s >= 90 else f"noch ca. {s} s" if s else ""
                if not re.match(r"^\d+_\d+$", m[3]):  # generate.py prints the frame (2_3), job scripts a phase
                    t.phase = m[3]
            if NOISE.search(line) or "\r" in line:
                continue
            if not m or not t.log or not re.search(r"\[\d+/\d+\]", t.log[-1]):
                t.add_log(line)
            else:
                t.log[-1] = line  # progress lines replace each other
        self._end(t, t.proc.wait())

    def _end(self, t: Task, code):
        with self.lock:
            failed = t.state == "running" and code != 0  # not when a person stopped it
            if t.state == "running":
                t.state = "done" if code == 0 else "error"
            t.exit = code
            t.finished = time.time()
            if failed and t.device == "gpu" and self.gpu_fallback and (again := self.on_server(t)):
                t.retry = True
                t.add_log("(Fehler auf der GPU: Der Auftrag läuft jetzt auf dem Server weiter.)")
                self.tasks.append(again)  # in the same step: pages never see this head without a job
            if t.state == "done":
                t.progress, t.eta, t.phase = 1.0, "", "fertig"
            else:
                t.eta = ""
            self.done_at = t.finished
            pod = t.pod
            self._save()
        if self.on_end and t.started:
            secs = t.finished - t.started
            usd = secs / 3600 * ((pod or {}).get("cost_hr") or 0.69) if t.device == "gpu" else 0.0
            try:
                self.on_end(t, secs, usd)
            except Exception as e:  # noqa: BLE001
                t.add_log(f"(Verbrauch nicht gespeichert: {e})")
        if pod and self.pool:
            # a good job keeps the GPU warm, unless more GPU jobs wait (they take it over right away in pump)
            self.pool.release(pod, ok=code == 0)
        self.pump()

    # ---- stopping
    def stop(self, tid=None) -> bool:
        """Stop one job (or the newest running one). A waiting job is only taken out of the line."""
        with self.lock:
            t = self.get(tid) if tid else next((x for x in reversed(self.tasks) if x.state == "running"), None)
            if not t or t.state not in ("queued", "running"):
                return False
            was = t.state
            t.state, t.finished = "stopped", time.time()
            t.add_log("(Abgebrochen.)")
            if was == "running" and t.proc and t.proc.poll() is None:
                t.proc.terminate()
            elif was == "queued":
                self.done_at = t.finished
            self._save()
        self.pump()
        return True

    def get(self, tid):
        with self.lock:
            return next((t for t in self.tasks if t.id == tid), None)

    # ---- status
    def list(self, owner=None):
        """All jobs (owner None), or only one account's jobs. "ahead" = jobs before it in its line, of all accounts."""
        with self.lock:
            active = [t for t in self.tasks if t.state in ("queued", "running")]
            ended, seen = [], {}
            for t in reversed([t for t in self.tasks if t not in active]):  # keep the last finished jobs of every account
                seen[t.owner] = seen.get(t.owner, 0) + 1
                if seen[t.owner] <= KEEP_DONE:
                    ended.append(t)
            self.tasks = [t for t in self.tasks if t in active or t in ended]
            if owner is None:
                ended = ended[:KEEP_DONE]
            show = [t for t in active + ended if owner is None or t.owner == owner]
            done = self.done_at if owner is None else max((t.finished for t in show if t.finished), default=None)
            return {"jobs": [{**t.public(), "ahead": self.ahead(t)} for t in show], "done_at": done,
                    "gpu": self.pool.status() if self.pool else {"available": False, "pods": []},
                    "cpu_busy": any(t.state == "running" and t.device == "cpu" for t in active)}

    def legacy(self, page=None, owner=None):
        """The old /api/render answer (one job): the running one of this page, else its newest."""
        with self.lock:
            mine = [t for t in self.tasks if (page is None or t.page == page) and (owner is None or t.owner == owner)]
            t = next((x for x in reversed(mine) if x.state == "running"), None) or \
                next((x for x in reversed(mine) if x.state == "queued"), None) or (mine[-1] if mine else None)
            if not t:
                return {"running": False, "name": None, "exit": None, "progress": None, "eta": "", "log": "", "done_at": None}
            busy = t.state in ("queued", "running")
            o = t.public(log=True)
            o.update(running=busy, queued=t.state == "queued", exit=None if busy else (t.exit if t.state != "stopped" else -15),
                     done_at=t.finished, ahead=self.ahead(t))
            return o

    def ahead(self, t: Task) -> int:
        """Jobs before this one in the same line."""
        if t.state != "queued":
            return 0
        same = [x for x in self.tasks if x.device == t.device and x.state in ("queued", "running")]
        return same.index(t)

    # ---- restart
    def _save(self):
        if not self.note:
            return
        keep = [t.note() for t in self.tasks if t.state in ("queued", "running")]
        try:
            if keep:
                self.note.write_text(json.dumps(keep))
            else:
                self.note.unlink(missing_ok=True)
        except OSError:
            pass

    def beat(self):
        """While jobs wait or run, touch the note every 5 s: a second server (during an update) sees that we are at work."""
        while True:
            time.sleep(5)
            try:
                if self.note and self.note.exists():
                    self.note.touch()
            except OSError:
                pass

    def resume(self, old_note: Path | None = None):
        """Jobs that waited or ran when the server stopped: queue them again (after the old server went quiet)."""
        def run():
            notes = [n for n in (self.note, old_note) if n]
            while any(n.exists() and time.time() - n.stat().st_mtime < 30 for n in notes):
                time.sleep(5)
            items = []
            if self.note and self.note.exists():
                try:
                    items = json.loads(self.note.read_text())
                except ValueError:
                    items = []
            if old_note and old_note.exists():  # the note of the editor before the queue: one job
                try:
                    j = json.loads(old_note.read_text())
                    if not (j.get("script", "").endswith("job.py") and "gpu" in j.get("args", [])):
                        items.append({**j, "device": "cpu", "page": "driver" if "driver7x7" in j.get("script", "") else "editor"})
                except ValueError:
                    pass
                old_note.unlink(missing_ok=True)
            for j in items:
                try:
                    self.add(j["name"], j["args"], Path(j["work"]), j.get("script", "generate.py"), j.get("device", "cpu"),
                             j.get("page", "editor"), j.get("head"), j.get("label"), resumed=True, owner=j.get("owner", "admin"))
                except (KeyError, TypeError):
                    pass
            self.beat()  # only now: before, the note's age tells whether the old server is still at work
        threading.Thread(target=run, daemon=True).start()
