"""Runtime-independent project state: projects/<slug>/state.json (schema rf/pipeline-state@1).

- Every read-modify-write happens under `mutate(P)`: an exclusive fcntl lock on projects/<slug>/.state.lock (released
  by the kernel if the process dies, so it can never go stale) and an atomic, fsynced replace of state.json.
- A runtime lease coordinates Claude Code and Codex: the runtime that last changed the project holds it for
  `pipeline.lease_minutes`; a mutating command from the OTHER runtime is refused while the lease is fresh unless it
  passes --takeover (recorded in the history). A stale lease is simply replaced.
- Tool stages run inside `stage(P, key, fingerprint)`: marked running with pid + host before, done with the
  fingerprint and output hashes after, failed on an exception. A `running` record whose process is gone is
  `interrupted` (never done): `reconcile()` reports it and the stage runs again.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import socket
import time

from ..common import load_json
from . import runtime as RT

SCHEMA = "rf/pipeline-state@1"


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _path(P):
    return P.path("state.json")


def read(P):
    st = load_json(_path(P), None)
    if st is None:
        st = {"schema": SCHEMA, "project": P.slug, "mode": P.meta.get("mode", "supervised") if os.path.exists(P.path("project.json")) else "supervised",
              "stages": {}, "lease": None, "metrics": {}, "history": []}
    return st


def _write(P, st):
    from .schema import check
    errs = check("pipeline-state", st)
    if errs:
        raise SystemExit("refusing to write an invalid state.json:\n  " + "\n  ".join(errs[:10]))
    p = _path(P)
    tmp = f"{p}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


@contextlib.contextmanager
def locked(P):
    """the project's mutation lock (blocking, kernel-released on crash)"""
    os.makedirs(P.dir, exist_ok=True)
    f = open(P.path(".state.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


TAKEOVER = {"on": False}


def _lease_check(P, st):
    rt = RT.detect()
    lease = st.get("lease") or {}
    from .policy import policy
    mins = policy(P).get("lease_minutes", 20)
    fresh = lease and time.time() - lease.get("ts", 0) < mins * 60
    if fresh and lease.get("runtime") != rt and rt != "shell":
        if not TAKEOVER["on"]:
            raise SystemExit(f"{P.slug} is being worked on from {lease['runtime']} (last change {lease.get('at')}, lease "
                             f"{mins} min). Finish or stop there first, or pass --takeover to move the project to {rt}.")
        st["history"].append({"at": now(), "event": "takeover", "from": lease.get("runtime"), "to": rt})
    if rt != "shell":
        st["lease"] = {"runtime": rt, "at": now(), "ts": time.time(), "pid": os.getpid(), "host": socket.gethostname()}


@contextlib.contextmanager
def mutate(P, lease=True):
    with locked(P):
        st = read(P)
        if lease:
            _lease_check(P, st)
        yield st
        st["history"] = st["history"][-400:]
        _write(P, st)


def alive(pid, host):
    if host != socket.gethostname():
        return True  # cannot tell from here: treat as live (a takeover is explicit)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def stage_status(P, key, st=None):
    st = st or read(P)
    r = st["stages"].get(key)
    if r and r["status"] == "running" and not alive(r.get("pid", -1), r.get("host", "")):
        return dict(r, status="interrupted")
    return r


def reconcile(P):
    """mark running stages whose process is gone as interrupted; return their keys"""
    out = []
    with mutate(P, lease=False) as st:
        for k, r in st["stages"].items():
            if r["status"] == "running" and not alive(r.get("pid", -1), r.get("host", "")):
                r.update(status="interrupted", error="the process stopped before the stage finished")
                st["history"].append({"at": now(), "event": "interrupted", "stage": k})
                out.append(k)
    return out


def file_hash(p):
    import hashlib
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


@contextlib.contextmanager
def stage(P, key, fingerprint, outputs=()):
    """run a tool stage: running -> done | failed. `outputs` are project-relative paths hashed on success; a done
    stage whose outputs are missing or changed is not trusted (see valid())"""
    rt = RT.detect()
    with mutate(P) as st:
        r = st["stages"].get(key, {})
        if r.get("status") == "running" and alive(r.get("pid", -1), r.get("host", "")) and r.get("pid") != os.getpid():
            raise SystemExit(f"{key} is already running (pid {r['pid']} on {r.get('host')}, {r.get('runtime')})")
        st["stages"][key] = {"status": "running", "fingerprint": fingerprint, "attempts": r.get("attempts", 0) + 1,
                             "runtime": rt, "pid": os.getpid(), "host": socket.gethostname(), "started": now()}
    t0 = time.time()
    try:
        yield
    except BaseException as e:
        with mutate(P, lease=False) as st:
            st["stages"][key].update(status="failed", finished=now(), seconds=round(time.time() - t0, 1), error=str(e)[-400:])
            st["history"].append({"at": now(), "event": "failed", "stage": key, "runtime": rt})
        raise
    outs = {o: file_hash(P.path(o)) for o in outputs if os.path.exists(P.path(o))}
    missing = [o for o in outputs if o not in outs]
    with mutate(P, lease=False) as st:
        if missing:
            st["stages"][key].update(status="failed", finished=now(), error=f"outputs missing: {missing}")
        else:
            st["stages"][key].update(status="done", finished=now(), seconds=round(time.time() - t0, 1), outputs=outs, attempts=0)
            st["history"].append({"at": now(), "event": "done", "stage": key, "runtime": rt, "seconds": round(time.time() - t0, 1)})
    if missing:
        raise SystemExit(f"{key}: finished without its outputs {missing}: not marked done")


def record_done(P, key, fingerprint, outputs=(), note="", cache=None):
    """mark a tool stage done without running it (a cache hit, or a migrated pre-v3 result that was verified)"""
    with mutate(P) as st:
        outs = {o: file_hash(P.path(o)) for o in outputs if os.path.exists(P.path(o))}
        st["stages"][key] = {"status": "done", "fingerprint": fingerprint, "attempts": 0, "runtime": RT.detect(),
                             "finished": now(), "outputs": outs, **({"cache": cache} if cache else {})}
        st["history"].append({"at": now(), "event": "recorded", "stage": key, "note": note})


def valid(P, key, fingerprint, st=None, deep=False):
    """a tool stage is reusable when it is done for THIS fingerprint and its outputs are still there (deep: unchanged)"""
    r = (st or read(P))["stages"].get(key)
    if not r or r["status"] != "done" or r.get("fingerprint") != fingerprint:
        return False
    for o, h in (r.get("outputs") or {}).items():
        if not os.path.exists(P.path(o)):
            return False
        if deep and file_hash(P.path(o)) != h:
            return False
    return True


def bump(P, counter, key):
    with mutate(P, lease=False) as st:
        c = st["metrics"].setdefault(counter, {})
        c[key] = c.get(key, 0) + 1
        return c[key]


def metric(P, counter, key):
    return read(P)["metrics"].get(counter, {}).get(key, 0)
