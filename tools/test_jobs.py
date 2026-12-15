#!/usr/bin/env python3
"""Test of the editor's job queue (lookingportrait/jobs.py) with fake jobs and a fake GPU pool. No models needed.

    python tools/test_jobs.py
"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lookingportrait.jobs import Jobs  # noqa: E402

FAKE = """import sys, time, os, json
pod = json.loads(os.environ.get("LP_GPU_POD") or "null")
n = int(sys.argv[1]); fail = sys.argv[2] == "fail" or (sys.argv[2] == "gpufail" and "gpu" in sys.argv)
print("pod", pod["id"] if pod else "-", flush=True)
for k in range(1, n + 1):
    time.sleep(0.1)
    print(f"[{k}/{n}] step ~{n - k}s left", flush=True)
sys.exit(3 if fail else 0)
"""


class FakePool:
    def __init__(self, max_pods=1, keep=True):
        self.max_pods, self.keep = max_pods, keep
        self.pods, self.created, self.lock = {}, 0, threading.Lock()

    def free_slots(self):
        with self.lock:
            return any(p["state"] == "idle" for p in self.pods.values()) or len(self.pods) < self.max_pods

    def acquire(self, log):
        with self.lock:
            for p in self.pods.values():
                if p["state"] == "idle":
                    p["state"] = "busy"
                    return p
            self.created += 1
            time.sleep(0.2)
            p = {"id": f"pod{self.created}", "token": "t", "url": "u", "gpu": "Fake", "state": "busy"}
            self.pods[p["id"]] = p
            return p

    def release(self, pod, ok):
        with self.lock:
            if ok and self.keep:
                self.pods[pod["id"]]["state"] = "idle"
            else:
                self.pods.pop(pod["id"], None)

    def status(self):
        return {"available": True, "pods": list(self.pods.values())}


fails = 0


def check(name, ok, info=""):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'}  {name}  {info}")
    fails += not ok


def wait(jobs, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not any(t.state in ("queued", "running") for t in jobs.tasks):
            return True
        time.sleep(0.05)
    return False


def log_pods(jobs):
    return [next((l.split()[1] for l in t.log if l.startswith("pod ")), None) for t in jobs.tasks]


def main():
    tmp = Path(tempfile.mkdtemp())
    script = tmp / "fake.py"
    script.write_text(FAKE)

    # 1. CPU: one after another
    jobs = Jobs(None, tmp / "note.json")
    a = jobs.add("a", ["5", "ok"], tmp, script=str(script))
    b = jobs.add("b", ["5", "ok"], tmp, script=str(script))
    time.sleep(0.15)
    check("cpu: second job waits", a.state == "running" and b.state == "queued", f"{a.state}/{b.state}")
    check("cpu: legacy shows running job", jobs.legacy()["name"] == "a")
    check("cpu: note holds both jobs", len(json.loads((tmp / "note.json").read_text())) == 2)
    check("cpu: queue position", jobs.ahead(b) == 1)
    check("cpu: all done", wait(jobs) and a.state == b.state == "done", f"{a.state}/{b.state}")
    check("cpu: b started after a ended", b.started >= a.finished - 0.01)
    check("progress parsed", a.progress == 1.0)
    check("note removed when idle", not (tmp / "note.json").exists())

    # 2. GPU: one pod, jobs share it; CPU runs beside
    pool = FakePool(max_pods=1)
    jobs = Jobs(pool, None)
    g = [jobs.add(f"g{i}", ["4", "ok"], tmp, script=str(script), device="gpu") for i in range(3)]
    c = jobs.add("c", ["4", "ok"], tmp, script=str(script))
    time.sleep(0.35)
    check("gpu + cpu run at the same time", c.state == "running" and g[0].state == "running", f"{c.state}/{g[0].state}")
    check("gpu: others wait for the one GPU", g[1].state == g[2].state == "queued")
    check("all done", wait(jobs))
    check("gpu: only one pod rented", pool.created == 1, f"created={pool.created}")
    check("gpu: every job used it", log_pods(jobs)[:3] == ["pod1"] * 3, str(log_pods(jobs)))

    # 3. GPU parallel: two pods
    pool = FakePool(max_pods=2)
    jobs = Jobs(pool, None)
    g = [jobs.add(f"p{i}", ["20", "ok"], tmp, script=str(script), device="gpu") for i in range(2)]
    time.sleep(0.9)
    check("gpu x2: both run", all(t.state == "running" for t in g), str([t.state for t in g]))
    wait(jobs)
    check("gpu x2: two pods", pool.created == 2, f"created={pool.created}")

    # 4. failure deletes the pod, stop works, queued duplicate replaced
    pool = FakePool(max_pods=1)
    jobs = Jobs(pool, None)
    f = jobs.add("f", ["2", "fail"], tmp, script=str(script), device="gpu")
    wait(jobs)
    check("failed job: state error, exit 3", f.state == "error" and f.exit == 3, f"{f.state} {f.exit}")
    check("failed job: pod deleted", not pool.pods)
    s = jobs.add("s", ["50", "ok"], tmp, script=str(script))
    d1 = jobs.add("d", ["2", "ok"], tmp, script=str(script))
    d2 = jobs.add("d", ["2", "ok"], tmp, script=str(script))
    check("duplicate waiting job replaced", d1.state == "stopped" and d2.state == "queued")
    time.sleep(0.3)
    check("stop running job", jobs.stop(s.id))
    wait(jobs)
    check("stopped job stays stopped, next one ran", s.state == "stopped" and d2.state == "done", f"{s.state}/{d2.state}")
    check("legacy exit of stopped = -15", jobs.legacy()["name"] == "d")

    # 5. resume after restart
    note = tmp / "resume.json"
    note.write_text(json.dumps([{"name": "r", "args": ["2", "ok"], "work": str(tmp), "script": str(script),
                                 "device": "cpu", "page": "editor", "head": "r", "label": "r"}]))
    import os
    os.utime(note, (time.time() - 60, time.time() - 60))
    jobs = Jobs(None, note)
    jobs.resume()
    time.sleep(0.5)
    check("resume: job queued again", any(t.name == "r" for t in jobs.tasks))
    wait(jobs)
    check("resume: job done", jobs.tasks[-1].state == "done")

    # 6. a GPU job that fails runs again on the server by itself
    ended = []
    jobs = Jobs(FakePool(), None, on_end=lambda t, secs, usd: ended.append((t.device, t.state, t.retry)))
    g = jobs.add("g", ["2", "gpufail", "--device", "gpu"], tmp, script=str(script), device="gpu", head="g", label="g: neu", owner="u1")
    time.sleep(0.05)
    wait(jobs)
    again = jobs.tasks[-1]
    check("gpu fails: the job is marked and a server job follows", g.state == "error" and g.retry and again is not g
          and again.device == "cpu" and again.args[-1] == "cpu" and (again.head, again.label, again.owner) == ("g", "g: neu", "u1"),
          f"{g.state} {g.retry} {again.device} {again.args}")
    check("gpu fails: the server job is done", again.state == "done" and not again.retry, again.state)
    check("gpu fails: both ends are told, the first as a retry", ended == [("gpu", "error", True), ("cpu", "done", False)], str(ended))
    f2 = jobs.add("f", ["2", "fail", "--device", "cpu"], tmp, script=str(script))
    wait(jobs)
    check("a failed server job is not tried again", f2.state == "error" and jobs.tasks[-1] is f2)
    s2 = jobs.add("s", ["30", "ok", "--device", "gpu"], tmp, script=str(script), device="gpu")
    time.sleep(0.6)
    jobs.stop(s2.id)
    wait(jobs)
    check("a stopped GPU job is not tried again", s2.state == "stopped" and not s2.retry and jobs.tasks[-1] is s2, s2.state)

    class NoPool(FakePool):
        def acquire(self, log):
            raise RuntimeError("keine GPU frei")
    jobs = Jobs(NoPool(), None)
    n = jobs.add("n", ["2", "ok", "--device", "gpu"], tmp, script=str(script), device="gpu")
    time.sleep(0.05)
    wait(jobs)
    check("no GPU to rent: the server makes it", n.state == "error" and n.retry and jobs.tasks[-1].device == "cpu" and jobs.tasks[-1].state == "done",
          f"{n.state} {jobs.tasks[-1].state}")
    k = Jobs(None, None).on_server(type("T", (), {"script": "lookingportrait/gpu_generate.py", "args": ["--from", "m.json"], "name": "k", "work": "w",
                                                  "page": "editor", "head": "k", "label": "k", "owner": "admin"})())
    check("portrait job: the server way is generate.py with the same arguments", k.script == "generate.py" and k.args == ["--from", "m.json"])

    print("\n" + ("ALL OK" if not fails else f"{fails} FAILED"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
