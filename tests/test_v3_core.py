"""V3 core: schemas, artifacts, state, locking, the stage graph, dependency invalidation, approvals, routing, context
packages, runtime adapters. Mocked runtimes (RF_RUNTIME): these prove the workspace logic, NOT native delegation."""
from __future__ import annotations

import json
import multiprocessing
import os
import signal
import subprocess
import sys
import time

import pytest

from rf.core import artifacts as A
from rf.core import commands as C
from rf.core import pipeline as PL
from rf.core import schema
from rf.core import state as S
from tests import v3_fixture as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def runtime(monkeypatch):
    monkeypatch.setenv("RF_RUNTIME", "claude-code")
    S.TAKEOVER["on"] = False


def to_reels(P, tmp, decisions=None):
    """content plan -> review -> selection -> approval -> reels"""
    cp = F.content_plan()
    C.submit_cmd(P, "content-plan", None, "content-strategist", F.write(tmp, "cp.json", cp))
    C.submit_cmd(P, "content-review", None, "content-critic", F.write(tmp, "cr.json", F.review(cp, decisions or {})))
    C.select_stage(P)
    C.approve_hook(P, "selection", "approved", "user said: go")
    from rf.render import approve
    approve(P, "selection", None, "approved", "user said: go")
    from rf.reels import init_reels
    C.reels_stage(P, init_reels(P))
    return cp


def narrative(P, tmp, rid, **kw):
    rp = dict(A.data(P, "reel-plan", rid))
    rp["story"] = {"structure": "problem>insight>solution", "purpose": "p", "audience": "a", "takeaway": "t", "promise": "x",
                   "delivers": "y", "threads": []}
    rp["editorial"] = {"meaning_check": "each join keeps his position unchanged, verified", "reorder_why": "verdict first"}
    rp.update(kw)
    return C.submit_cmd(P, "reel-plan", rid, "content-strategist", F.write(tmp, f"rp-{rid}.json", rp))


def design(P, tmp, rid, title="عنوان", template="poster"):
    rp = A.data(P, "reel-plan", rid)
    C.submit_cmd(P, "visual-plan", rid, "creative-director", F.write(tmp, f"vp-{rid}.json", F.visual_plan(rp)))
    C.submit_cmd(P, "asset-requests", rid, "creative-director", F.write(tmp, f"ar-{rid}.json", {"requests": []}))
    C.submit_cmd(P, "publishing-plan", rid, "publishing-designer", F.write(tmp, f"pp-{rid}.json", F.publishing_plan(title, template)))


# ------------------------------------------------------------------ schemas

def test_every_schema_loads_and_the_validator_rejects_bad_data():
    for n in schema.names():
        schema.load(n)
    assert schema.check("word-timestamps", [{"w": "سلام", "s": 0.1, "e": 0.4}]) == []
    assert schema.check("word-timestamps", [{"w": "سلام", "s": "x"}])
    assert any("missing required" in e for e in schema.check("publishing-plan", {"titles": {}}))
    assert any("at least 8" in e for e in schema.check("publishing-plan", {**F.publishing_plan(), "titles": {"options": [], "chosen": 0}}))


def test_quality_report_cannot_approve_without_looking(tmp_path):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    rid = P.reel_ids()[0]
    qr = {"status": "approved", "creative": {"scores": {"hook": 8}, "assessment": "fine"}, "technical": {"assessment": "ok", "checks": {}},
          "inspection": {"methods": ["metadata"], "media": ["preview.mp4"]}, "issues": [], "unverified": [], "summary": "s"}
    with pytest.raises(SystemExit, match="without looking at the picture"):
        A.submit(P, "quality-report", qr, "quality-reviewer", rid)
    qr["inspection"]["methods"] = ["contact-sheet", "sampled-frames"]
    with pytest.raises(SystemExit, match="unverified"):
        A.submit(P, "quality-report", qr, "quality-reviewer", rid)


# ------------------------------------------------------------------ artifacts

def test_artifacts_are_versioned_immutable_owned_and_idempotent(tmp_path):
    P = F.make(tmp_path)
    cp = F.content_plan()
    with pytest.raises(SystemExit, match="does not own"):
        A.submit(P, "content-plan", cp, "creative-director")
    e1 = A.submit(P, "content-plan", cp, "content-strategist", inputs=PL.inputs_for(P, "content-plan"))
    e2 = A.submit(P, "content-plan", cp, "content-strategist", inputs=PL.inputs_for(P, "content-plan"))
    assert e1["meta"]["version"] == e2["meta"]["version"] == 1
    cp["candidates"][0]["title"] = "تازه"
    e3 = A.submit(P, "content-plan", cp, "content-strategist", inputs=PL.inputs_for(P, "content-plan"))
    assert e3["meta"]["version"] == 2 and A.versions(P, "content-plan") == [1, 2]
    assert A.data(P, "content-plan", version=1)["candidates"][0]["title"] != "تازه"
    assert e3["meta"]["runtime"] == "claude-code" and e3["meta"]["model"] == "opus"
    bad = F.content_plan()
    bad["candidates"][0]["hook_options"] = bad["candidates"][0]["hook_options"][:1]
    with pytest.raises(SystemExit, match="invalid"):
        A.submit(P, "content-plan", bad, "content-strategist")
    assert A.head_version(P, "content-plan") == 2


def test_content_review_must_cover_every_candidate(tmp_path):
    P = F.make(tmp_path)
    cp = F.content_plan()
    C.submit_cmd(P, "content-plan", None, "content-strategist", F.write(tmp_path, "cp.json", cp))
    r = F.review(cp, {})
    r["reviews"] = r["reviews"][:2]
    with pytest.raises(SystemExit, match="every candidate"):
        C.submit_cmd(P, "content-review", None, "content-critic", F.write(tmp_path, "cr.json", r))


# ------------------------------------------------------------------ state, locks, leases, interruption

def _bump(path, n):
    os.environ["RF_RUNTIME"] = "claude-code"
    from rf.common import Project
    P = Project(path)
    for _ in range(n):
        S.bump(P, "test", "k")


def test_state_updates_are_atomic_under_concurrent_processes(tmp_path):
    P = F.make(tmp_path)
    ps = [multiprocessing.Process(target=_bump, args=(P.dir, 40)) for _ in range(3)]
    [p.start() for p in ps]
    [p.join() for p in ps]
    assert S.metric(P, "test", "k") == 120
    assert schema.check("pipeline-state", json.load(open(P.path("state.json")))) == []


def test_runtime_lease_blocks_the_other_runtime_until_takeover(tmp_path, monkeypatch):
    P = F.make(tmp_path)
    S.bump(P, "x", "y")
    with S.mutate(P):
        pass
    monkeypatch.setenv("RF_RUNTIME", "codex")
    with pytest.raises(SystemExit, match="being worked on from claude-code"):
        with S.mutate(P):
            pass
    S.TAKEOVER["on"] = True
    with S.mutate(P):
        pass
    st = S.read(P)
    assert st["lease"]["runtime"] == "codex" and st["history"][-1]["event"] == "takeover"


def test_a_killed_stage_is_interrupted_never_done(tmp_path):
    P = F.make(tmp_path)
    code = ("import os,time,sys; sys.path.insert(0, %r); os.environ['RF_RUNTIME']='codex'\n"
            "from rf.common import Project; from rf.core import state as S\n"
            "P=Project(%r)\nS.TAKEOVER['on']=True\nwith S.stage(P,'r01:final','fp1',['deliverables/r01/reel.mp4']):\n"
            "    open(P.path('started'),'w').write('1'); time.sleep(60)\n") % (ROOT, P.dir)
    pr = subprocess.Popen([sys.executable, "-c", code])
    for _ in range(100):
        if os.path.exists(P.path("started")):
            break
        time.sleep(0.1)
    assert S.read(P)["stages"]["r01:final"]["status"] == "running"
    pr.send_signal(signal.SIGKILL)
    pr.wait()
    assert S.stage_status(P, "r01:final")["status"] == "interrupted"
    assert S.reconcile(P) == ["r01:final"]
    assert not S.valid(P, "r01:final", "fp1")


def test_a_stage_without_its_outputs_is_not_done(tmp_path):
    P = F.make(tmp_path)
    with pytest.raises(SystemExit, match="outputs"):
        with S.stage(P, "r01:production", "fp", ["missing.mp4"]):
            pass
    assert S.read(P)["stages"]["r01:production"]["status"] == "failed"


# ------------------------------------------------------------------ the graph

def test_project_flow_critic_gates_selection_and_review_loop_is_bounded(tmp_path, monkeypatch):
    P = F.make(tmp_path)
    assert PL.next_actions(P)[0]["role"] == "content-strategist"
    cp = F.content_plan()
    C.submit_cmd(P, "content-plan", None, "content-strategist", F.write(tmp_path, "cp.json", cp))
    a = PL.next_actions(P)[0]
    assert a["role"] == "content-critic" and a["stage"] == "content-review"
    ctx = open(a["context"], encoding="utf-8").read()
    assert "private-risk" not in ctx and '"rationale"' not in ctx and "S5:" in ctx   # no self-assessment, source evidence
    for rnd in range(3):
        C.submit_cmd(P, "content-review", None, "content-critic", F.write(tmp_path, "cr.json", F.review(cp, {"c02": "revise", "c03": "reject"})))
        a = PL.next_actions(P)[0]
        if rnd < 2:
            assert a["role"] == "content-strategist" and "revise" in a["why"]
            cp["candidates"][1]["title"] = f"v{rnd}"
            C.submit_cmd(P, "content-plan", None, "content-strategist", F.write(tmp_path, "cp.json", cp))
    assert a["stage"] == "selection"                       # bounded: 3 rounds, then selection
    out = C.select_stage(P)
    assert [s["id"] for s in out["selected"]] == ["c01"]   # only what the critic approved
    assert PL.next_actions(P)[0]["checkpoint"] == "scenario-approval"


def test_dependency_invalidation_and_targeted_regeneration(tmp_path):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    r1, r2, r3 = P.reel_ids()
    acts = PL.next_actions(P)
    assert acts[0]["stage"] == "narrative" and acts[0]["reels"] == [r1, r2, r3]
    for r in (r1, r2, r3):
        narrative(P, tmp_path, r)
        design(P, tmp_path, r, title=f"عنوان {r}")
    from rf.core.compose import compose
    from rf.reels import package_hash, plan_hash
    for r in (r1, r2, r3):
        assert [x for x in PL.reel_status(P, r) if x[1] != "done"][0][0] == "compose"
        compose(P, r)
    v1, p1 = plan_hash(compose(P, r1, False)[0]), package_hash(compose(P, r1, False)[0])
    # a cover change: packaging only, the video fingerprint is unchanged
    design_pp = F.publishing_plan("عنوان تازه", "metaphor")
    C.submit_cmd(P, "publishing-plan", r1, "publishing-designer", F.write(tmp_path, "pp2.json", design_pp))
    plan, changed = compose(P, r1, False)
    assert changed and plan_hash(plan) == v1 and package_hash(plan) != p1
    assert PL.fresh(P, "visual-plan", r1)
    # a narrative change: visual + publishing of THAT reel go stale, other reels untouched, no re-transcription
    narrative(P, tmp_path, r2, segments=list(reversed(A.data(P, "reel-plan", r2)["segments"])))
    assert not PL.fresh(P, "visual-plan", r2) and not PL.fresh(P, "publishing-plan", r2)
    assert PL.fresh(P, "visual-plan", r3) and PL.fresh(P, "publishing-plan", r3)
    assert S.valid(P, "transcribe", PL.transcribe_fp(P))
    st = dict((s, x) for s, x, _ in PL.reel_status(P, r2))
    assert st["visual"] == "stale" and st["publishing"] == "stale"
    # a scenario edit for one candidate invalidates only that reel's narrative
    cp = A.data(P, "content-plan")
    cp["candidates"][2]["takeaway"] = "تغییر"
    C.submit_cmd(P, "content-plan", None, "content-strategist", F.write(tmp_path, "cp3.json", cp))
    assert PL.fresh(P, "reel-plan", r1) and not PL.fresh(P, "reel-plan", r3)


def test_title_dependency_is_explicit_when_the_video_quotes_it(tmp_path):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    r = P.reel_ids()[0]
    narrative(P, tmp_path, r)
    design(P, tmp_path, r)
    vp = dict(A.data(P, "visual-plan", r), uses_title=True)
    C.submit_cmd(P, "visual-plan", r, "creative-director", F.write(tmp_path, "vp.json", vp))
    assert PL.fresh(P, "visual-plan", r)
    C.submit_cmd(P, "publishing-plan", r, "publishing-designer", F.write(tmp_path, "pp.json", F.publishing_plan("دیگر")))
    assert not PL.fresh(P, "visual-plan", r)


def test_approvals_persist_across_runtimes_and_go_stale_on_change(tmp_path, monkeypatch):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    fp = A.fp(P, "selection")
    assert PL.approved(P, "scenario-approval", fp) == "approved"
    monkeypatch.setenv("RF_RUNTIME", "codex")
    S.TAKEOVER["on"] = True
    assert ("scenario-approval", "done", "") in PL.project_status(P)       # not asked again in the other runtime
    assert all(a.get("checkpoint") != "scenario-approval" for a in PL.next_actions(P))
    assert PL.approved(P, "scenario-approval", "a-different-selection") is None


def test_autonomous_mode_needs_the_users_words_and_skips_checkpoints(tmp_path):
    P = F.make(tmp_path, mode="supervised")
    with pytest.raises(SystemExit, match="user's own words"):
        C.set_mode(P, "autonomous")
    C.set_mode(P, "autonomous", "run it all, I'll check the finals")
    from rf.common import Project
    P = Project(P.dir)
    cp = F.content_plan()
    C.submit_cmd(P, "content-plan", None, "content-strategist", F.write(tmp_path, "cp.json", cp))
    C.submit_cmd(P, "content-review", None, "content-critic", F.write(tmp_path, "cr.json", F.review(cp, {})))
    out = C.select_stage(P)
    assert out["status"] == "approved" and PL.approved(P, "scenario-approval", A.fp(P, "selection")) == "approved"
    assert PL.next_actions(P)[0]["stage"] == "reels"


def test_collaborative_mode_adds_checkpoints(tmp_path):
    P = F.make(tmp_path, mode="collaborative")
    to_reels(P, tmp_path)
    r = P.reel_ids()[0]
    narrative(P, tmp_path, r)
    st = dict((s, x) for s, x, _ in PL.reel_status(P, r))
    assert st["narrative-approval"] == "wait"
    C.approve_hook(P, r, "approved", "hook is good", checkpoint="narrative-approval")
    assert dict((s, x) for s, x, _ in PL.reel_status(P, r))["narrative-approval"] == "done"


def test_revision_requests_route_to_the_owner_and_close_on_submit(tmp_path):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    r = P.reel_ids()[0]
    narrative(P, tmp_path, r)
    design(P, tmp_path, r)
    q = C.revise_cmd(P, r, "cover", "a calmer cover")
    a = PL.next_actions(P)[0]
    assert a["role"] == "publishing-designer" and a["submit"].endswith(f"--resolves {q['id']}")
    assert "a calmer cover" in open(a["context"], encoding="utf-8").read()
    C.submit_cmd(P, "publishing-plan", r, "publishing-designer", F.write(tmp_path, "pp.json", F.publishing_plan("آرام")), resolves=[q["id"]])
    assert PL.requests(P) == []
    for aspect, role in (("hook", "content-strategist"), ("scene", "creative-director"), ("subtitles", "video-producer"), ("caption", "publishing-designer")):
        assert C.revise_cmd(P, r, aspect, "x")["route"]["role"] == role


def test_quality_issues_route_by_stage(tmp_path):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    r = P.reel_ids()[0]
    A.submit(P, "render-report", {"kind": "preview", "outputs": {}, "metrics": {}, "checks": {}, "status": "ok"}, "tool", r)
    narrative(P, tmp_path, r)
    design(P, tmp_path, r)
    qr = {"status": "revise", "creative": {"scores": {"hook": 6}, "assessment": "slow"}, "technical": {"assessment": "ok", "checks": {}},
          "inspection": {"methods": ["contact-sheet", "sampled-frames"], "media": ["p.mp4"]}, "unverified": ["motion"], "summary": "s",
          "issues": [{"component": "motion", "severity": "major", "stage": "visual", "problem": "p", "fix": "f", "evidence": "f0012.jpg"},
                     {"component": "cover", "severity": "minor", "stage": "publishing", "problem": "p", "fix": "f", "evidence": "cover.png"}]}
    C.submit_cmd(P, "quality-report", r, "quality-reviewer", F.write(tmp_path, "qr.json", qr))
    made = C.route_cmd(P, r)
    assert sorted(m["route"]["role"] for m in made) == ["creative-director", "publishing-designer"]
    assert S.metric(P, "quality_rounds", r) == 1


def test_context_packages_are_compact(tmp_path):
    P = F.make(tmp_path)
    to_reels(P, tmp_path)
    r = P.reel_ids()[0]
    narrative(P, tmp_path, r)
    from rf.core.context import package
    cd = open(package(P, "creative-director", r, "visual"), encoding="utf-8").read()
    assert "digest.md" not in cd and "words.md" in cd and "capabilities --search" in cd
    assert len(cd) < 12000


# ------------------------------------------------------------------ adapters

def test_runtime_adapters_are_in_sync_with_the_canonical_agents():
    from rf.core import adapters
    assert adapters.check() == []
    import tomllib
    for role in adapters.roles():
        cl = open(os.path.join(ROOT, ".claude", "agents", f"rf-{role}.md"), encoding="utf-8").read()
        cx = tomllib.load(open(os.path.join(ROOT, ".codex", "agents", f"{role}.toml"), "rb"))
        _, body = adapters.parse(os.path.join(ROOT, "agents", f"{role}.md"))
        assert body.strip() in cl and body.strip() in cx["developer_instructions"]
        assert cx["name"] == role and cx["model"] and cx["model_reasoning_effort"]
        assert f"name: rf-{role}" in cl and "\nmodel: " in cl


def test_model_profiles_resolve_per_runtime():
    from rf.core import runtime as RT
    assert RT.profile("content-strategist", "claude-code")["model"] == "opus"
    assert RT.profile("video-producer", "claude-code")["model"] == "sonnet"
    assert RT.profile("content-critic", "codex")["effort"] == "high"
    assert RT.detect({"CLAUDECODE": "1"}) == "claude-code"
    assert RT.detect({"CODEX_SANDBOX": "seatbelt"}) == "codex"
    assert RT.detect({}) == "shell"


def test_a_pre_split_approval_survives_a_cover_change_after_migration():
    from rf.reels import approval_current, legacy_hash, package_hash
    plan = {"segments": [{"w": [0, 10]}], "framing": {}, "captions": {}, "beats": [], "style": {},
            "cover": {"title": "a"}, "caption": "c"}
    a = {"status": "approved", "at": "2026-01-01T00:00:00", "plan_hash": legacy_hash(plan)}
    raw = dict(a)
    assert C.pin_pre_split(a, plan) and a["package_hash"] == package_hash(plan)
    assert not C.pin_pre_split(a, plan)                      # idempotent
    plan["cover"] = {"title": "b"}
    assert not approval_current(raw, plan)                   # the unpinned record would lose the video approval
    assert approval_current(a, plan) and a["package_hash"] != package_hash(plan)   # pinned: only packaging re-opens
