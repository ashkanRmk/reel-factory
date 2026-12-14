"""The V3 stage graph: what is done, what is stale, and the next executable actions.

Nothing here depends on a conversation: every answer is computed from the workspace (artifacts, state.json,
approvals, the engine's own files). A stage is DONE when its output exists for the CURRENT fingerprint of its
inputs; change an input and exactly the stages downstream of it become stale (one reel never touches another).

  project: ingest -> transcribe -> content-plan (strategist) <-> content-review (critic, bounded) -> selection
           -> [scenario-approval] -> reels (scaffold)
  reel:    narrative (strategist) -> [narrative-approval]
           -> visual (creative director) -> [visual-approval] -> assets (producer, only if requested)
           -> publishing (publishing designer, parallel with visual) -> [packaging-approval]
           -> compose (tool) -> plan-review (critic, fresh, bounded) -> production (producer: rf prepare)
           -> quality-review (quality reviewer, bounded) -> [preview-approval] -> final (rf finish) -> delivered
           packaging-only change after final: package (rf repackage), never a re-render.
[checkpoints] run in the modes config/pipeline.json gives them.
"""
from __future__ import annotations

import os

from ..common import ROOT, load_json, sig
from . import artifacts as A
from . import state as S
from .policy import policy

RF = os.path.join(ROOT, "bin", "rf")
ROLE_STAGE_KINDS = {"content-plan": "content-plan", "content-review": "content-review", "narrative": "reel-plan",
                    "visual": "visual-plan", "publishing": "publishing-plan", "assets": "asset-manifest", "quality-review": "quality-report"}


# ---------------------------------------------------------------- fingerprints

def source_fp(P):
    m = P.meta
    return sig(m.get("source_sig"), m.get("fps"))


def ingest_fp(P):
    return sig("ingest", source_fp(P), P.cfg["analysis"])


def transcribe_fp(P):
    t = P.cfg["transcribe"]
    files = [os.path.join(ROOT, t.get(k, "")) for k in ("terms", "glossary")]
    return sig("transcribe", ingest_fp(P), t, [S.file_hash(f) if os.path.isfile(f) else None for f in files])


def scenario_fp(P, cid):
    cp = A.data(P, "content-plan") or {}
    c = next((c for c in cp.get("candidates", []) if c.get("id") == cid), None)
    return A.data_hash(c) if c else None


def input_fps(a):
    return {i["kind"]: i["fingerprint"] for i in (a or {}).get("meta", {}).get("inputs", [])}


def inputs_for(P, kind, rid=None, d=None):
    """the input references an artifact of this kind is computed from, as of NOW"""
    if kind == "content-plan":
        return [A.ref(P, "source-index")]
    if kind == "content-review":
        return [A.ref(P, "content-plan")]
    if kind == "reel-plan":
        cid = (d or A.data(P, "reel-plan", rid) or {}).get("candidate")
        return [{"kind": "scenario", "reel": rid, "version": A.head_version(P, "content-plan"), "fingerprint": scenario_fp(P, cid) or "-"}]
    if kind in ("visual-plan", "asset-requests"):
        refs = [A.ref(P, "reel-plan", rid)]
        vp = d if kind == "visual-plan" and d is not None else A.data(P, "visual-plan", rid)
        if (vp or {}).get("uses_title"):
            refs.append(A.ref(P, "publishing-plan", rid))
        return refs
    if kind == "publishing-plan":
        return [A.ref(P, "reel-plan", rid)]
    if kind == "asset-manifest":
        return [A.ref(P, "asset-requests", rid)]
    if kind == "quality-report":
        return [A.ref(P, "render-report", rid), A.ref(P, "publishing-plan", rid)]
    return []


def fresh(P, kind, rid=None):
    """the current version of `kind` was made from the current versions of its inputs"""
    a = A.get(P, kind, rid)
    if not a:
        return False
    have = input_fps(a)
    return all(have.get(r["kind"]) == r["fingerprint"] for r in inputs_for(P, kind, rid, a["data"]))


def video_fp(P, rid):
    from ..reels import plan_hash
    plan = load_json(P.reel_dir(rid, "plan.json"), None)
    return sig("video", plan_hash(plan), A.fp(P, "asset-manifest", rid)) if plan else None


# ---------------------------------------------------------------- checkpoints & approvals

def mode(P):
    return P.meta.get("mode") or policy(P)["default_mode"]


def checkpoint_on(P, name):
    return mode(P) in policy(P)["checkpoints"].get(name, {}).get("modes", [])


def approvals(P):
    d = P.path("approvals")
    return [load_json(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith(".json")] if os.path.isdir(d) else []


def approved(P, checkpoint, fingerprint, rid=None):
    """the latest decision for this checkpoint (and reel) on THIS subject; None when there is none"""
    for a in reversed(approvals(P)):
        if a["checkpoint"] == checkpoint and a.get("reel") == rid and a["subject"]["fingerprint"] == fingerprint:
            return a["status"]
    return None


def record_approval(P, checkpoint, subject_kind, fingerprint, status, by="user", note="", rid=None, ids=None):
    import time
    from .schema import check
    rec = {"checkpoint": checkpoint, "reel": rid, "subject": {"kind": subject_kind, "fingerprint": fingerprint}, "status": status,
           "by": by, "note": note, "mode": mode(P), "at": S.now(), "runtime": __import__("rf.core.runtime", fromlist=["x"]).detect()}
    if ids is not None:
        rec["ids"] = ids
    errs = check("approval", rec)
    if errs:
        raise SystemExit("approval invalid: " + "; ".join(errs))
    d = P.path("approvals")
    os.makedirs(d, exist_ok=True)
    name = f"{time.strftime('%Y%m%dT%H%M%S')}-{int(time.time() * 1000) % 1000:03d}-{checkpoint}{'-' + rid if rid else ''}.json"
    from ..common import save_json
    save_json(os.path.join(d, name), rec)
    with S.mutate(P, lease=False) as st:
        st["history"].append({"at": S.now(), "event": "approval", "checkpoint": checkpoint, "reel": rid, "status": status, "by": by})
    return rec


# ---------------------------------------------------------------- revision requests

def requests(P, status="open", rid=None):
    d = P.path("requests")
    out = [load_json(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith(".json")] if os.path.isdir(d) else []
    return [r for r in out if (status is None or r["status"] == status) and (rid is None or r.get("reel") == rid)]


def add_request(P, rid, aspect, note, by="user", source="chat", permanent=False):
    from ..common import save_json
    from .schema import check
    rt = policy(P)["routing"]["aspects"].get(aspect) or policy(P)["routing"]["aspects"]["other"]
    n = len(requests(P, None)) + 1
    r = {"id": f"q{n:03d}", "reel": rid, "aspect": aspect, "note": note, "route": dict(rt), "status": "open", "by": by,
         "source": source, "permanent": permanent, "at": S.now()}
    errs = check("revision-request", r)
    if errs:
        raise SystemExit("revision request invalid: " + "; ".join(errs))
    save_json(P.path("requests", f"{r['id']}.json"), r)
    with S.mutate(P, lease=False) as st:
        st["history"].append({"at": S.now(), "event": "request", "id": r["id"], "reel": rid, "aspect": aspect, "role": rt["role"]})
    return r


def close_request(P, qid, by="", status="done"):
    from ..common import save_json
    p = P.path("requests", f"{qid}.json")
    r = load_json(p)
    r.update(status=status, resolved_by=by)
    save_json(p, r)


def sync_dashboard_requests(P):
    """revision requests typed into the dashboard (approvals.json requests) become routed requests, once"""
    from ..common import save_json
    st = load_json(P.path("approvals.json"), None)
    if not st:
        return
    changed = False
    alias = {"scenario": "scenario", "hook": "hook", "title": "title", "cover": "cover", "style": "visual", "subtitles": "subtitles",
             "caption": "caption", "scene": "scene", "visual": "visual"}
    for q in st.get("requests", []):
        if not q.get("done") and not q.get("v3"):
            r = add_request(P, q["reel"], alias.get(q["aspect"], "other"), q.get("note") or q["aspect"], "user", "dashboard")
            q["v3"] = r["id"]
            changed = True
    if changed:
        save_json(P.path("approvals.json"), st)


# ---------------------------------------------------------------- reel status

def reel_ids(P):
    return P.reel_ids()


def next_narratives(P):
    return [r for r in P.reel_ids() if (reel_status(P, r) or [("", "done", "")])[0][1] != "done" and reel_status(P, r)[0][0] == "narrative"]


def legacy_reel(P, rid):
    return os.path.exists(P.reel_dir(rid, "legacy-plan.json")) and not A.get(P, "reel-plan", rid)


def reel_status(P, rid, st=None):
    """ordered (stage, status, detail) for one reel; status in done | todo | stale | wait | blocked | n/a"""
    from ..quality import state as review_state
    from ..reels import approval_current, package_hash
    from ..render import file_hash
    st = st or S.read(P)
    L = policy(P)["loops"]
    out = []
    legacy = legacy_reel(P, rid)
    plan = load_json(P.reel_dir(rid, "plan.json"), None)

    def add(stage, status, detail=""):
        out.append((stage, status, detail))
    appr0 = load_json(P.path("approvals.json"), {}).get("reels", {}).get(rid, {})
    if plan and appr0.get("status") == "rejected" and approval_current(appr0, plan):
        add("rejected", "blocked", f"rejected by the user{': ' + appr0['note'] if appr0.get('note') else ''} (a revision request reopens it)")
        return out
    if legacy:
        add("narrative", "done", "pre-V3 plan (legacy-plan.json); a revision upgrades it")
        add("visual", "done", "pre-V3")
        add("publishing", "done", "pre-V3" if not A.get(P, "publishing-plan", rid) else f"publishing-plan v{A.head_version(P, 'publishing-plan', rid)} over the pre-V3 plan")
        if any(A.get(P, k, rid) for k in ("visual-plan", "publishing-plan")):
            from .compose import compose
            plan2, changed = compose(P, rid, write=False)
            if changed:
                add("compose", "todo")
                return out
            plan = plan2
    else:
        rp = A.get(P, "reel-plan", rid)
        narr = bool(rp) and rp["meta"]["role"] in ("content-strategist", "legacy-import") and fresh(P, "reel-plan", rid)
        add("narrative", "done" if narr else ("stale" if rp and rp["meta"]["role"] != "tool" else "todo"))
        if checkpoint_on(P, "narrative-approval"):
            add("narrative-approval", "done" if narr and approved(P, "narrative-approval", A.fp(P, "reel-plan", rid), rid) == "approved" else "wait")
        vis = fresh(P, "visual-plan", rid) and fresh(P, "asset-requests", rid)
        add("visual", "done" if vis else ("stale" if A.get(P, "visual-plan", rid) else "todo"))
        if checkpoint_on(P, "visual-approval"):
            add("visual-approval", "done" if vis and approved(P, "visual-approval", A.fp(P, "visual-plan", rid), rid) == "approved" else "wait")
        reqs = (A.data(P, "asset-requests", rid) or {}).get("requests", [])
        if reqs:
            man = fresh(P, "asset-manifest", rid)
            unres = [u for u in (A.data(P, "asset-manifest", rid) or {}).get("unresolved", [])
                     if any(r["id"] == u.get("request") and r.get("required", True) for r in reqs)]
            add("assets", "blocked" if man and unres else ("done" if man else "todo"), f"{len(unres)} required asset(s) unresolved" if unres else "")
        pub = fresh(P, "publishing-plan", rid)
        add("publishing", "done" if pub else ("stale" if A.get(P, "publishing-plan", rid) else "todo"))
        if checkpoint_on(P, "packaging-approval"):
            add("packaging-approval", "done" if pub and approved(P, "packaging-approval", A.fp(P, "publishing-plan", rid), rid) == "approved" else "wait")
        if all(s == "done" for _, s, _ in out):
            from .compose import compose
            plan2, changed = compose(P, rid, write=False)
            add("compose", "todo" if changed or not plan else "done")
            if changed:
                return out
            plan = plan2
    if not plan:
        return out
    # plan review (the existing creative gate: pinned to the video hash)
    rs = review_state(P, rid)
    last = rs.get("last")
    from ..reels import plan_hash
    ph = plan_hash(plan)
    if rs["ok"]:
        add("plan-review", "done", rs["why"])
    elif last and last.get("video_hash") == ph:
        dec = last["decision"]
        add("plan-review", "blocked" if dec in ("blocked", "user-decision") else "revise", f"round {last['round']}: {last['score']} {dec}")
        return out
    else:
        rounds = len(load_json(P.reel_dir(rid, "review.json"), {"rounds": []}).get("rounds", []))
        if legacy and S.read(P).get("legacy", {}).get("reviews_waived", {}).get(rid) == ph:
            add("plan-review", "done", "pre-V3 reel approved by the user before the review gate existed")
        else:
            add("plan-review", "todo", f"{rounds} earlier round(s)")
            return out
    # production (rf prepare): cut + build + snaps + cover/caption/SRT + preview
    vfp = video_fp(P, rid)
    prod = S.valid(P, f"{rid}:production", vfp, st)
    import glob
    from ..deliver import finals_name
    pv = os.path.exists(P.reel_dir(rid, "finals", f"{finals_name(P, rid)} (preview).mp4"))
    add("production", "done" if prod and pv else ("running" if (S.stage_status(P, f"{rid}:production", st) or {}).get("status") == "running" else "todo"))
    if out[-1][1] != "done":
        return out
    # quality review on the actual preview
    qr = A.get(P, "quality-report", rid)
    qfresh = fresh(P, "quality-report", rid)
    if not qfresh and st.get("legacy", {}).get("quality_waived", {}).get(rid) == vfp:
        add("quality-review", "done", "pre-V3 reel the user approved before the quality reviewer existed")
        qr = None
    elif not qfresh:
        add("quality-review", "todo" if not qr else "stale")
        return out
    qs = qr["data"]["status"] if qr else "waived"
    qrounds = S.metric(P, "quality_rounds", rid)
    if qs == "manual-review" or (qs == "revise" and qrounds >= L["quality_rounds"]):
        add("quality-review", "blocked", "manual review: the quality gate keeps failing" if qs == "revise" else "the reviewer asked for a manual review")
        return out
    if qs == "revise":
        add("quality-review", "revise", f"{len(qr['data']['issues'])} issue(s)")
        return out
    if qs != "waived":
        add("quality-review", "done")
    # preview approval (the existing gate: video pinned to plan hash + built page; packaging separately)
    appr = load_json(P.path("approvals.json"), {}).get("reels", {}).get(rid, {})
    vid_ok = appr.get("status") == "approved" and approval_current(appr, plan) and appr.get("index_hash") == file_hash(P.reel_dir(rid, "project", "index.html"))
    pkg_ok = vid_ok and (appr.get("package_hash") in (None, package_hash(plan)))
    if appr.get("status") == "rejected" and approval_current(appr, plan):
        add("preview-approval", "blocked", "rejected by the user")
        return out
    if vid_ok and not pkg_ok and not S.valid(P, f"{rid}:package-out", package_hash(plan), st):
        # the packaging changed after the video approval: render the new cover first, so the user approves what
        # they can see (rf repackage; the video is not rendered again)
        add("package", "todo", "the new packaging is not rendered yet")
        return out
    add("preview-approval", "done" if vid_ok and pkg_ok else "wait",
        "video" if not vid_ok else ("" if pkg_ok else "packaging only: the video approval stands"))
    if not vid_ok:
        return out
    fin = S.valid(P, f"{rid}:final", vfp, st) and os.path.exists(P.path("deliverables", rid, "reel.mp4"))
    if not fin and S.read(P).get("legacy", {}).get("finals", {}).get(rid) == vfp:
        fin = os.path.exists(P.path("deliverables", rid, "reel.mp4"))
    add("final", "done" if fin else "todo")
    if not fin:
        return out
    if not pkg_ok:
        add("packaging-approval", "wait", "packaging changed after the approval")
        return out
    pk = package_hash(plan)
    delivered = S.valid(P, f"{rid}:package", pk, st) or st.get("legacy", {}).get("packages", {}).get(rid) == pk
    add("package", "done" if delivered else "todo")
    return out


# ---------------------------------------------------------------- project status

def project_status(P, st=None):
    st = st or S.read(P)
    L = policy(P)["loops"]
    out = []
    leg = st.get("legacy", {})

    def add(stage, status, detail=""):
        out.append((stage, status, detail))
    add("ingest", "done" if S.valid(P, "ingest", ingest_fp(P), st) else "todo")
    if out[-1][1] != "done":
        return out
    add("transcribe", "done" if S.valid(P, "transcribe", transcribe_fp(P), st) and A.get(P, "source-index") else "todo")
    if out[-1][1] != "done":
        return out
    if leg.get("content"):
        add("content-plan", "done", "pre-V3 candidates")
        add("content-review", "done", "pre-V3: selection approved by the user before the batch critic existed")
    else:
        add("content-plan", "done" if fresh(P, "content-plan") else ("stale" if A.get(P, "content-plan") else "todo"))
        if out[-1][1] != "done":
            return out
        cr = A.get(P, "content-review")
        if not fresh(P, "content-review"):
            add("content-review", "todo" if not cr else "stale")
            return out
        rounds = S.metric(P, "content_rounds", A.fp(P, "source-index"))
        rev = [r for r in cr["data"]["reviews"] if r["decision"] == "revise"]
        if rev and rounds < L["content_review_rounds"]:
            add("content-review", "revise", f"{len(rev)} scenario(s) to revise (round {rounds} of {L['content_review_rounds']})")
            return out
        add("content-review", "done", f"{sum(r['decision'] == 'approve' for r in cr['data']['reviews'])} approved")
    sel = A.get(P, "selection")
    sfp = sig("selection", A.fp(P, "content-plan"), A.fp(P, "content-review"))
    if leg.get("content"):
        add("selection", "done" if os.path.exists(P.path("analysis/selection.json")) else "todo")
    else:
        add("selection", "done" if sel and S.valid(P, "selection", sfp, st) else "todo")
    if out[-1][1] != "done":
        return out
    sel_fp = A.fp(P, "selection") or A.data_hash(load_json(P.path("analysis/selection.json"), {}).get("selected", []))
    if checkpoint_on(P, "scenario-approval"):
        legacy_ok = leg.get("content") and load_json(P.path("analysis/selection.json"), {}).get("status") == "approved"
        dec = approved(P, "scenario-approval", sel_fp)
        add("scenario-approval", "done" if dec == "approved" or legacy_ok else ("blocked" if dec in ("rejected", "changes") else "wait"),
            {"changes": "the user asked for changes: route them to the strategist (rf revise <slug> - scenario \"...\")"}.get(dec, ""))
        if out[-1][1] != "done":
            return out
    want = {f"r{s['order']:02d}-{s['id']}" for s in load_json(P.path("analysis/selection.json"), {}).get("selected", [])}
    have = set(P.reel_ids())
    add("reels", "done" if want <= have else "todo", f"{len(want - have)} to scaffold" if want - have else "")
    return out


# ---------------------------------------------------------------- next actions

def _rf(*a):
    return " ".join([RF, *[str(x) for x in a]])


def _delegate(P, role, stage, rid, why, kind=None, extra=""):
    from .context import package
    ctx = package(P, role, rid, stage)
    kind = kind or ROLE_STAGE_KINDS.get(stage)
    draft = P.path("drafts", f"{kind}{'.' + rid if rid else ''}.json") if kind else None
    act = {"type": "delegate", "role": role, "stage": stage, "reel": rid, "why": why, "context": ctx, "fresh_context": True,
           "agent": {"claude-code": f"rf-{role}", "codex": role}}
    if kind:
        act["draft"] = draft
        act["submit"] = _rf("submit", P.slug, kind, *(["--reel", rid] if rid else []), "--role", role, "--file", draft)
    if extra:
        act["note"] = extra
    return act


def next_actions(P, limit=None):
    """the executable next steps, in order. A host orchestrator (Claude Code or Codex) loops: rf next -> do -> rf next"""
    S.reconcile(P)
    sync_dashboard_requests(P)
    pol = policy(P)
    st = S.read(P)
    acts = []
    # open revision requests come first: they are what the user asked for
    for r in requests(P):
        role, stage = r["route"]["role"], r["route"]["stage"]
        if role == "orchestrator":
            acts.append({"type": "orchestrator", "request": r["id"], "reel": r.get("reel"), "why": r["note"]})
        else:
            a = _delegate(P, role, stage, r.get("reel"), f"revision request {r['id']} ({r['aspect']}): {r['note']}")
            if "submit" in a:
                a["submit"] += f" --resolves {r['id']}"
            acts.append(a)
    if acts:
        return acts[:limit] if limit else acts
    ps = project_status(P, st)
    stage, status, detail = ps[-1]
    if status != "done":
        if stage in ("ingest", "transcribe"):
            acts.append({"type": "tool", "stage": stage, "command": _rf(stage, P.slug), "why": "deterministic preprocessing (cached)"})
        elif stage == "content-plan":
            acts.append(_delegate(P, "content-strategist", "content-plan", None, "read the whole video and propose the candidate reels"
                                  + (" (the source index changed)" if status == "stale" else "")))
        elif stage == "content-review":
            if status == "revise":
                acts.append(_delegate(P, "content-strategist", "content-plan", None, f"revise the scenarios the critic sent back: {detail}"))
            else:
                acts.append(_delegate(P, "content-critic", "content-review", None, "independent critique of every candidate (fresh context)"))
        elif stage == "selection":
            acts.append({"type": "tool", "stage": "selection", "command": _rf("select", P.slug), "why": "deterministic, critic-gated selection"})
        elif stage == "scenario-approval":
            acts.append({"type": "checkpoint", "checkpoint": stage, "status": status, "ask": pol["checkpoints"][stage]["ask"],
                         "dashboard": _rf("dashboard", P.slug), "record": _rf("approve", P.slug, "selection", "--note", '"<the user\'s words>"'),
                         "why": detail})
        elif stage == "reels":
            acts.append({"type": "tool", "stage": "reels", "command": _rf("reels", P.slug), "why": "scaffold the approved reels"})
        return acts
    preparing, rendering = 0, 0
    narratives = []
    for rid in reel_ids(P):
        rs = reel_status(P, rid, st)
        todo = [x for x in rs if x[1] != "done"]
        if not todo:
            continue
        stage, status, detail = todo[0]
        if status == "running":
            rendering += 1
            continue
        if stage == "narrative":
            narratives.append(rid)
            continue
        if stage in ("visual", "publishing", "assets", "compose", "plan-review"):
            if stage != "compose" and preparing >= pol["resources"]["reel_preparation_parallel"]:
                continue
            preparing += stage != "compose"
            if stage == "visual":
                acts.append(_delegate(P, "creative-director", "visual", rid, "design the visual experience of the approved narrative"))
                pubs = [x for x in todo if x[0] == "publishing"]
                if pubs:
                    acts.append(_delegate(P, "publishing-designer", "publishing", rid, "titles, cover and caption (parallel with the visual plan)"))
            elif stage == "publishing":
                acts.append(_delegate(P, "publishing-designer", "publishing", rid, "titles, cover and caption"))
            elif stage == "assets":
                if status == "blocked":
                    acts.append({"type": "blocked", "reel": rid, "stage": stage, "why": detail + ": the creative director picks the fallback (rf revise ... visual)"})
                else:
                    acts.append(_delegate(P, "video-producer", "assets", rid, "retrieve and validate the requested assets"))
            elif stage == "compose":
                acts.append({"type": "tool", "stage": "compose", "reel": rid, "command": _rf("compose", P.slug, rid), "why": "merge the approved plans into plan.json and check it"})
            elif stage == "plan-review":
                if status == "revise":
                    acts.append({"type": "tool", "stage": "plan-review", "reel": rid, "command": _rf("route", P.slug, rid),
                                 "why": f"the critic asked for changes ({detail}): route each issue to its owner"})
                elif status == "blocked":
                    acts.append({"type": "blocked", "reel": rid, "stage": stage, "why": detail + ": show the user; only they can override (rf review --override)"})
                else:
                    acts.append(_delegate(P, "content-critic", "plan-review", rid, "independent pre-production review of the composed plan",
                                          kind=None, extra=f"write the draft per the agent instructions, then run: {_rf('review', P.slug, rid)}"))
            continue
        if stage.endswith("-approval") and status == "wait":
            if stage == "preview-approval":
                flag = []
            elif stage == "packaging-approval" and detail:
                flag = ["--package"]
            else:
                flag = ["--checkpoint", stage]
            acts.append({"type": "checkpoint", "checkpoint": stage, "reel": rid, "ask": pol["checkpoints"].get(stage, {}).get("ask", ""),
                         "record": _rf("approve", P.slug, rid, *flag, "--note", '"<the user\'s words>"'),
                         "dashboard": _rf("dashboard", P.slug)})
            continue
        if status == "blocked":
            acts.append({"type": "blocked", "reel": rid, "stage": stage, "why": detail})
            continue
        if stage == "production":
            if rendering >= pol["resources"]["heavy_render_parallel"]:
                continue
            rendering += 1
            acts.append(_delegate(P, "video-producer", "production", rid, "rf prepare: cut, build, snapshots, packaging, preview",
                                  kind=None, extra=f"run: {_rf('prepare', P.slug, rid)}"))
        elif stage == "quality-review":
            if status != "revise" and preparing >= pol["resources"]["reel_preparation_parallel"]:
                continue
            preparing += status != "revise"
            if status == "revise":
                acts.append({"type": "tool", "stage": "quality-review", "reel": rid, "command": _rf("route", P.slug, rid),
                             "why": "the quality reviewer asked for changes: route each issue to its stage"})
            else:
                acts.append(_delegate(P, "quality-reviewer", "quality-review", rid, "inspect the actual preview, cover and captions",
                                      extra=f"first run: {_rf('evidence', P.slug, rid)}"))
        elif stage == "final":
            if rendering >= pol["resources"]["heavy_render_parallel"]:
                continue
            rendering += 1
            acts.append({"type": "tool", "stage": "final", "reel": rid, "command": _rf("finish", P.slug, rid), "role": "video-producer",
                         "why": "approved: final render, final technical QA, delivery"})
        elif stage == "package":
            acts.append({"type": "tool", "stage": "package", "reel": rid, "command": _rf("repackage", P.slug, rid),
                         "why": "packaging changed after the approval: render the new cover / title / caption (no video render)"})
    if narratives:
        acts.insert(0, _delegate(P, "content-strategist", "narrative", None if len(narratives) > 1 else narratives[0],
                                 f"finalise the narrative (token-level reel plan) of {', '.join(narratives)} in one context",
                                 kind="reel-plan", extra="submit one file per reel: " + _rf("submit", P.slug, "reel-plan", "--reel", "<rid>",
                                                                                                "--role", "content-strategist", "--file", P.path("drafts", "reel-plan.<rid>.json"))))
        if len(narratives) > 1:
            acts[0].pop("submit", None)
            acts[0].pop("draft", None)
            acts[0]["reels"] = narratives
    if not acts:
        reels = reel_ids(P)
        if reels and all(all(s == "done" for _, s, _ in reel_status(P, r, st)) for r in reels):
            acts.append({"type": "done", "why": "every reel is delivered", "command": _rf("deliver", P.slug)})
        else:
            acts.append({"type": "wait", "why": "nothing executable right now (a render is running, or every open item waits on the user)"})
    return acts[:limit] if limit else acts
