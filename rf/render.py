"""Stage 8 + 11: previews, the approval gate and the final render, through Ghost Editor's finals.py (HyperFrames
pinned in scripts/HF_VERSION). Renders queue on a cross-process semaphore (config render.concurrency, default 1: one
HyperFrames render with hf_workers browser workers is what a 24 GB Mac sustains next to a plate encode)."""
from __future__ import annotations

import hashlib
import os
import time

from .common import PY, Project, ghost, load_json, run, save_json, slot
from .deliver import finals_name
from .reels import approval_current, package_hash, plan_hash


def file_hash(p):
    return hashlib.sha1(open(p, "rb").read()).hexdigest()[:12] if os.path.exists(p) else None


def manifest(P: Project, rid):
    plan = load_json(P.reel_dir(rid, "plan.json"))
    m = {"out": P.reel_dir(rid, "finals"), "language": "FA",
         "reels": [{"project": P.reel_dir(rid, "project"), "code": f"R{plan.get('order', 0):02d}", "title": plan.get("title") or rid,
                    "style": "reel-factory", "profile": "talking-head", "name": finals_name(P, rid),
                    "workers": P.cfg["render"]["hf_workers"], "no_music": False}]}
    p = P.reel_dir(rid, "finals", "manifest.json")
    save_json(p, m)
    return p


def finals(P: Project, rid, step, extra=()):
    G = ghost(P.cfg)
    log = P.reel_dir(rid, "finals", f"{step}.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    cmd = [PY, os.path.join(G, "scripts", "finals.py"), step, "--batch", manifest(P, rid), *extra]
    if step in ("preview", "render"):
        with slot("render", P.cfg["render"]["concurrency"]):
            t0 = time.time()
            run(cmd)
            print(f"{rid}: {step} took {time.time() - t0:.0f} s")
    else:
        run(cmd)


def preview(P: Project, rid):
    finals(P, rid, "preview")
    pv = P.reel_dir(rid, "finals", finals_name(P, rid) + " (preview).mp4")
    if not os.path.exists(pv):
        raise SystemExit(f"{rid}: the preview did not render (see reels/{rid}/finals/)")
    st = load_json(P.path("approvals.json"), {"reels": {}})
    r = st.setdefault("reels", {}).setdefault(rid, {})
    if r.get("status") == "approved" and r.get("index_hash") != file_hash(P.reel_dir(rid, "project", "index.html")):
        r.update({"status": "pending", "note": (r.get("note", "") + " | build changed after the approval").strip(" |")})
    r.setdefault("status", "pending")
    r["preview"] = pv
    save_json(P.path("approvals.json"), st)
    return pv


def approve(P: Project, kind, rid=None, status="approved", note="", part="all"):
    """record a decision the USER made (dashboard button or their words in chat). A reel approval pins the video it was
    given for (plan video hash + built page) and, separately, the packaging (cover, title, caption): a video change
    needs a new preview and approval; a packaging change only a new packaging approval (`part="package"`), no render."""
    st = load_json(P.path("approvals.json"), {"reels": {}})
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    if kind == "selection":
        sel = load_json(P.path("analysis/selection.json"))
        sel["status"] = "approved" if status == "approved" else "changes"
        save_json(P.path("analysis/selection.json"), sel)
        st["selection"] = {"status": status, "note": note, "at": now, "ids": [s["id"] for s in sel["selected"]]}
    else:
        plan = load_json(P.reel_dir(rid, "plan.json"))
        cur = st.get("reels", {}).get(rid, {})
        if part == "package":
            rec = {**cur, "package_status": status, "package_hash": package_hash(plan), "package_note": note, "package_at": now}
        else:
            rec = {**cur, "status": status, "note": note, "at": now, "plan_hash": plan_hash(plan),
                   "index_hash": file_hash(P.reel_dir(rid, "project", "index.html")),
                   "package_status": status, "package_hash": package_hash(plan)}
        st.setdefault("reels", {})[rid] = rec
    save_json(P.path("approvals.json"), st)
    print(f"{kind} {rid or ''}{' packaging' if part == 'package' else ''}: {status}" + (f" ({note})" if note else ""))


def package_state(P: Project, rid):
    a = load_json(P.path("approvals.json"), {}).get("reels", {}).get(rid, {})
    plan = load_json(P.reel_dir(rid, "plan.json"))
    if not a.get("package_hash"):
        return a.get("status", "pending") if a.get("status") == "approved" and approval_current(a, plan) else "pending"
    return "stale" if a["package_hash"] != package_hash(plan) else a.get("package_status", "pending")


def gate(P: Project, rid):
    a = load_json(P.path("approvals.json"), {}).get("reels", {}).get(rid)
    plan = load_json(P.reel_dir(rid, "plan.json"))
    if not a or a.get("status") != "approved":
        raise SystemExit(f"{rid}: not approved. The user approves the preview in the dashboard (`rf dashboard`) before any final render.")
    if not approval_current(a, plan) or a.get("index_hash") != file_hash(P.reel_dir(rid, "project", "index.html")):
        raise SystemExit(f"{rid}: the plan or the build changed after the approval: make a new preview and get a new approval")


def final(P: Project, rid):
    gate(P, rid)
    finals(P, rid, "render", ["--no-nomusic"])
