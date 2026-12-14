"""Immutable, versioned, schema-validated artifacts: projects/<slug>/artifacts/<scope>/<kind>/v0001.json + HEAD.

scope is `_project` or a reel id. Every version is written once (O_EXCL) and never changed; HEAD names the current
one. An artifact is an envelope {schema, meta, data}: meta carries the project, reel, producing role, runtime and model
provenance, the input artifacts with their fingerprints, the data hash (= the artifact's fingerprint), the creation
time and the validation status. Only the owner role may submit a kind (KINDS); anything else goes through a revision
request to that owner. Submitting identical data with identical inputs is a no-op (no new version).
"""
from __future__ import annotations

import hashlib
import json
import os

from ..common import load_json
from . import runtime as RT
from .schema import check
from .state import mutate, now

# kind -> (owner roles, scope)
KINDS = {
    "source-metadata": (("tool",), "project"),
    "transcript": (("tool",), "project"),
    "source-index": (("tool",), "project"),
    "content-plan": (("content-strategist", "legacy-import"), "project"),
    "content-review": (("content-critic", "legacy-import"), "project"),
    "selection": (("tool", "orchestrator", "legacy-import"), "project"),
    "reel-plan": (("content-strategist", "tool", "legacy-import"), "reel"),
    "visual-plan": (("creative-director", "legacy-import"), "reel"),
    "asset-requests": (("creative-director", "legacy-import"), "reel"),
    "asset-manifest": (("tool", "video-producer"), "reel"),
    "publishing-plan": (("publishing-designer", "legacy-import"), "reel"),
    "render-report": (("tool", "video-producer"), "reel"),
    "quality-report": (("quality-reviewer",), "reel"),
    "approval": (("user", "tool"), "any"),
    "revision-request": (("user", "orchestrator", "tool", "content-critic", "quality-reviewer", "video-producer",
                          "content-strategist", "creative-director", "publishing-designer"), "any"),
}


def data_hash(data):
    return hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _dir(P, kind, reel=None):
    return P.path("artifacts", reel or "_project", kind)


def head_version(P, kind, reel=None):
    p = os.path.join(_dir(P, kind, reel), "HEAD")
    return int(open(p).read().strip()) if os.path.exists(p) else 0


def get(P, kind, reel=None, version=None):
    v = version or head_version(P, kind, reel)
    return load_json(os.path.join(_dir(P, kind, reel), f"v{v:04d}.json"), None) if v else None


def data(P, kind, reel=None, version=None):
    a = get(P, kind, reel, version)
    return a["data"] if a else None


def fp(P, kind, reel=None):
    a = get(P, kind, reel)
    return a["meta"]["fingerprint"] if a else None


def versions(P, kind, reel=None):
    d = _dir(P, kind, reel)
    return sorted(int(f[1:5]) for f in os.listdir(d) if f.startswith("v") and f.endswith(".json")) if os.path.isdir(d) else []


def ref(P, kind, reel=None):
    a = get(P, kind, reel)
    return {"kind": kind, "reel": reel, "version": a["meta"]["version"] if a else None, "fingerprint": a["meta"]["fingerprint"] if a else "-"}


def schema_errors(kind, d):
    return check(kind, d)


def semantic(P, kind, d, reel):
    """checks a JSON schema cannot express"""
    errs = []
    if kind == "content-plan":
        ids = set()
        for k, c in enumerate(d.get("candidates", [])):
            errs += [f"candidates[{k}] " + e for e in check("reel-scenario", c)]
            if c.get("id") in ids:
                errs.append(f"candidate id {c.get('id')} is not unique")
            ids.add(c.get("id"))
            if isinstance(c.get("hook_options"), list) and not 0 <= c.get("hook_chosen", -1) < len(c["hook_options"]):
                errs.append(f"{c.get('id')}: hook_chosen does not index hook_options")
    if kind == "content-review":
        plan = data(P, "content-plan")
        cids = {c["id"] for c in (plan or {}).get("candidates", [])}
        seen = {r["candidate"] for r in d.get("reviews", [])}
        if plan and seen != cids:
            errs.append(f"the review must cover every candidate exactly: missing {sorted(cids - seen)}, unknown {sorted(seen - cids)}")
        for r in d.get("reviews", []):
            if r.get("decision") == "revise" and not r.get("revisions"):
                errs.append(f"{r['candidate']}: decision revise needs actionable revisions")
            if r.get("decision") != "approve" and not r.get("weaknesses"):
                errs.append(f"{r['candidate']}: {r.get('decision')} without weaknesses")
    if kind == "publishing-plan":
        tt = d.get("titles", {})
        if not 0 <= tt.get("chosen", -1) < len(tt.get("options", [])):
            errs.append("titles.chosen does not index an option")
    if kind == "quality-report":
        m = set(d.get("inspection", {}).get("methods", []))
        if d.get("status") == "approved":
            if not m & {"full-video", "sampled-frames", "contact-sheet"}:
                errs.append("approved without looking at the picture: inspection.methods needs full-video, sampled-frames or contact-sheet")
            if any(i["severity"] in ("blocker", "major") for i in d.get("issues", [])):
                errs.append("approved with a blocker or major issue: status must be revise or manual-review")
            if "full-video" not in m and not d.get("unverified"):
                errs.append("no full-video inspection: list what could not be verified in `unverified`")
    if kind == "visual-plan":
        seen = set()
        for b in d.get("beats", []):
            if b.get("from", 0) > b.get("to", 0):
                errs.append(f"beat {b.get('type')} from {b.get('from')} > to {b.get('to')}")
        for j in d.get("joins", []):
            if j["after"] in seen:
                errs.append(f"two joins after segment {j['after']}")
            seen.add(j["after"])
    return errs


def submit(P, kind, d, role, reel=None, inputs=None, model=None, resolves=(), note="", runtime=None, quiet=False):
    """validate and store a new version; returns the envelope. Raises SystemExit with every error on invalid data."""
    if kind not in KINDS:
        raise SystemExit(f"unknown artifact kind {kind!r} ({', '.join(KINDS)})")
    owners, scope = KINDS[kind]
    if role not in owners:
        raise SystemExit(f"{role} does not own {kind} (owner: {', '.join(owners)}). Ask the owner through a revision "
                         f"request: rf revise {P.slug} {reel or '-'} <aspect> \"...\"")
    if scope == "reel" and not reel:
        raise SystemExit(f"{kind} is per reel: give the reel id")
    if scope == "project" and reel:
        raise SystemExit(f"{kind} is per project: no reel id")
    sch = kind if os.path.exists(os.path.join(os.path.dirname(__file__), "schemas", f"{kind}.schema.json")) else None
    errs = (check(sch, d) if sch else []) + semantic(P, kind, d, reel)
    if errs:
        raise SystemExit(f"{kind}{' ' + reel if reel else ''} is invalid ({len(errs)} error(s)); nothing was stored:\n  " + "\n  ".join(errs[:40]))
    inputs = inputs or []
    h = data_hash(d)
    rt = runtime or RT.detect()
    with mutate(P) as st:
        cur = get(P, kind, reel)
        if cur and cur["meta"]["data_hash"] == h and cur["meta"]["inputs"] == inputs:
            if not quiet:
                print(f"{kind}{' ' + reel if reel else ''}: unchanged (v{cur['meta']['version']})")
            return cur
        v = (max(versions(P, kind, reel)) if versions(P, kind, reel) else 0) + 1
        env = {"schema": f"rf/{kind}@1",
               "meta": {"project": P.slug, "reel": reel, "kind": kind, "version": v, "role": role, "runtime": rt,
                        "model": model or (RT.profile(role, rt).get("model") if role not in ("tool", "user", "legacy-import") else None),
                        "inputs": inputs, "fingerprint": h, "data_hash": h, "created": now(), "validation": "valid",
                        "resolves": list(resolves), "note": note},
               "data": d}
        e2 = check("envelope", env)
        if e2:
            raise SystemExit("envelope invalid: " + "; ".join(e2))
        dd = _dir(P, kind, reel)
        os.makedirs(dd, exist_ok=True)
        p = os.path.join(dd, f"v{v:04d}.json")
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(env, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        tmp = os.path.join(dd, f"HEAD.{os.getpid()}.tmp")
        open(tmp, "w").write(str(v))
        os.replace(tmp, os.path.join(dd, "HEAD"))
        st["history"].append({"at": now(), "event": "artifact", "kind": kind, "reel": reel, "version": v, "role": role, "runtime": rt})
    if not quiet:
        print(f"{kind}{' ' + reel if reel else ''}: v{v} stored ({role}, {rt})")
    return env

