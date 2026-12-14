"""rf: the reel-factory command line. Every step is deterministic and cached; the editorial steps (candidates.json,
the selection review, each reel's plan.json) are written by the agents between these commands (SKILL.md)."""
from __future__ import annotations

import argparse
import os
import sys

from .common import PY, Project, fmt_t, ghost, load_json, run


def P_(a):
    P = Project(a.project)
    if not os.path.exists(P.path("project.json")):
        raise SystemExit(f"no project at {P.dir}: `rf init <video>` first")
    return P


def cmd_init(a):
    from .ingest import init
    init(a.source, a.slug)


def cmd_ingest(a):
    from .core.commands import ingest_stage
    from .ingest import ingest
    P = P_(a)
    if a.force:
        return ingest(P, True)
    ingest_stage(P, lambda: ingest(P, False))


def cmd_transcribe(a):
    from .core.commands import source_artifacts, transcribe_stage
    from .transcribe import transcribe
    P = P_(a)
    if a.force or a.import_from:
        transcribe(P, a.force, a.import_from)
        from .core import pipeline as PL, state as S
        S.record_done(P, "transcribe", PL.transcribe_fp(P), ["transcript/tokens.json", "transcript/sentences.json", "transcript/digest.md"])
        return source_artifacts(P)
    transcribe_stage(P, lambda: transcribe(P, False, None))


def cmd_candidates(a):
    from .select import validate
    validate(P_(a))


def cmd_select(a):
    from .core.commands import select_stage
    select_stage(P_(a), a.max, a.min_score)


def cmd_approve(a):
    """record the USER's decision (or, with --policy, the mode's automatic one where the mode has no checkpoint)"""
    from .core import pipeline as PL
    from .core.commands import approve_hook
    from .render import approve
    P = P_(a)
    if a.policy:
        cp = "scenario-approval" if a.target == "selection" else (a.checkpoint or "preview-approval")
        if PL.checkpoint_on(P, cp):
            raise SystemExit(f"{cp} is a user checkpoint in {PL.mode(P)} mode: only the user approves it")
        a.note = f"policy: {PL.mode(P)} mode ({P.meta.get('mode_note', '')})"
    if a.target == "selection":
        approve(P, "selection", None, a.status, a.note)
        approve_hook(P, "selection", a.status, a.note, policy_=a.policy)
    else:
        if approve_hook(P, a.target, a.status, a.note, a.package, a.checkpoint, a.policy):
            print(f"{a.target} {a.checkpoint}: {a.status}")
            return
        approve(P, "reel", a.target, a.status, a.note, "package" if a.package else "all")


def cmd_reels(a):
    from .core.commands import reels_stage
    from .reels import init_reels
    P = P_(a)
    reels_stage(P, init_reels(P, a.only.split(",") if a.only else None))


def cmd_check(a):
    from .assets import check as asset_check
    from .quality import state
    from .reels import check_plan, normalize_plan_text
    P = P_(a)
    normalize_plan_text(P, a.reel)
    check_plan(P, a.reel)
    errs, credits = asset_check(P, a.reel)
    s = state(P, a.reel)
    print(f"{a.reel}: review: {s['why']}{'' if s['ok'] else ' (rf packet -> independent review -> rf review before rf prepare)'}")
    if errs:
        raise SystemExit(f"{a.reel}: asset errors")


def cmd_cut(a):
    from .assets import check as asset_check
    from .cut import cut
    from .quality import gate
    from .reels import check_plan, normalize_plan_text
    P = P_(a)
    normalize_plan_text(P, a.reel)
    check_plan(P, a.reel)
    if asset_check(P, a.reel, quiet=True)[0]:
        asset_check(P, a.reel)
        raise SystemExit(f"{a.reel}: asset errors")
    gate(P, a.reel)
    cut(P, a.reel, a.force)


def cmd_words(a):
    from .reels import print_words
    print_words(P_(a), a.ranges, a.context)


def cmd_search(a):
    from .reels import search
    search(P_(a), a.words)


def cmd_packet(a):
    from .quality import packet
    packet(P_(a), a.reel)


def cmd_review(a):
    from .quality import review
    review(P_(a), a.reel, a.override)


def cmd_batch(a):
    from .quality import batch
    batch(P_(a))


def cmd_capabilities(a):
    from .capabilities import build, search
    if a.search:
        return search(" ".join(a.search))
    build()


def cmd_asset(a):
    from . import assets
    P = P_(a)
    if a.action == "search":
        assets.search(P, a.reel, a.args[0], a.args[1:])
    elif a.action == "get":
        assets.get(P, a.reel, a.args[0], a.args[1], a.beat)
    elif a.action == "add":
        assets.add(P, a.reel, a.args[0], a.source, a.license, a.author, a.credit, a.what)
    elif a.action == "check":
        errs, credits = assets.check(P, a.reel)
        if credits:
            print("  credit in the caption: " + "; ".join(credits))
        if errs:
            raise SystemExit(1)


def cmd_requests(a):
    """the user's open per-part revision requests from the dashboard (scenario, hook, title, cover, style, subtitles,
    caption, scene); --done N marks one handled"""
    from .common import save_json
    P = P_(a)
    st = load_json(P.path("approvals.json"), {"reels": {}})
    rq = st.get("requests", [])
    if a.done is not None:
        rq[a.done]["done"] = True
        save_json(P.path("approvals.json"), st)
    route = {"title": "edit plan titles/cover -> rf repackage", "cover": "edit plan cover -> rf repackage",
             "caption": "edit plan caption -> rf repackage", "hook": "edit hooks + segment 0 -> review -> rf prepare",
             "scenario": "rewrite story/segments -> review -> rf prepare", "style": "edit style -> review -> rf prepare",
             "subtitles": "edit captions.fixes/breaks/mode -> rf prepare (cut cached)", "scene": "edit that beat -> rf prepare (cut cached)"}
    for k, r in enumerate(rq):
        if not r.get("done"):
            print(f"  [{k}] {r['reel']} {r['aspect']}: {r.get('note', '')}   ({route.get(r['aspect'], '')})")
    if not any(not r.get("done") for r in rq):
        print("  no open requests")


def cmd_captest(a):
    """mixed Persian-English caption typography check on given lines ("|" separates lines), or the built-in set"""
    from .subcheck import check_lines
    lines = [x.split() for x in a.text.split("|")] if a.text else MIXED
    errs, res = check_lines(lines, a.png)
    print(f"captest: {len(res['caps'])} card(s), {sum(len(c['words']) for c in res['caps'])} words: {'FAIL' if errs else 'PASS'}")
    for e in errs:
        print("  FAIL " + e)
    if a.png:
        print(f"  strip: {a.png}")
    if errs:
        raise SystemExit(1)


MIXED = [["با", "AI", "به", "جایی", "که"], ["debugging", "troubleshooting", "داره", "اون", "انجام", "می‌ده"],
         ["با", "codebase", "که", "زدیم", "تو", "backend،", "frontend"], ["از", "Visual", "Studio", "Code", "و", "GPT", "4"],
         ["پای", "حرف", "هر", "developer", "برید"], ["مثلاً", "6", "ماه", "طول", "بکشه"], ["سیستم", "multi-tenant", "با", "OIDC", "و", "SSE"]]


def cmd_repackage(a):
    from .core.commands import repackage_stage
    from .deliver import repackage
    P = P_(a)
    repackage_stage(P, a.reel, lambda: repackage(P, a.reel))
    from .dashboard import write
    write(P_(a))


def cmd_build(a):
    from .builder import build
    build(P_(a), a.reel)


def cmd_snap(a):
    P = P_(a)
    G = ghost(P.cfg)
    run([os.path.expanduser("~/.venvs/media/bin/python") if os.path.exists(os.path.expanduser("~/.venvs/media/bin/python")) else PY,
         os.path.join(G, "recipes", "seoul-list", "snap.py"), "beats", P.reel_dir(a.reel, "project")])


def cmd_assets(a):
    from .deliver import caption, cover, subtitles
    P = P_(a)
    cover(P, a.reel)
    caption(P, a.reel)
    n = len(subtitles(P, a.reel))
    print(f"{a.reel}: caption.txt, subtitles.srt ({n} cues) -> reels/{a.reel}/out/")


def cmd_preview(a):
    from .render import preview
    print(preview(P_(a), a.reel))


def cmd_prepare(a):
    """everything before the user's approval, for one reel: check, cut, build, snapshots, cover / caption / SRT, preview"""
    from .core.commands import prepare_stage
    P = P_(a)
    prepare_stage(P, a.reel, lambda: [f(a) for f in (cmd_cut, cmd_build, cmd_snap, cmd_assets, cmd_preview)])
    from .dashboard import write
    write(P)
    print(f"{a.reel}: ready for review in the dashboard (`rf dashboard {P.slug}`). Nothing renders at full quality before the approval.")


def cmd_render(a):
    from .render import final
    final(P_(a), a.reel)


def cmd_finish(a):
    """after the user's approval: final render -> Ghost Editor QA -> deliverables -> deliverable QA"""
    from .deliver import package
    from .qa import qa
    from .render import final, finals
    from .core.commands import finish_stage
    P = P_(a)

    def run_all():
        final(P, a.reel)
        finals(P, a.reel, "qa")
        package(P, a.reel)
        qa(P, a.reel)
    finish_stage(P, a.reel, run_all)
    from .dashboard import write
    write(P)


def cmd_qa(a):
    from .qa import qa
    qa(P_(a), a.reel)


def cmd_dashboard(a):
    from .dashboard import serve, write
    P = P_(a)
    p = write(P)
    print(f"static copy: {p}")
    if not a.static:
        serve(P, a.port)


def cmd_status(a):
    P = P_(a)
    if not a.engine:
        from .core.commands import print_status
        return print_status(P)
    m = P.meta
    print(f"{P.slug}: {os.path.basename(m['source'])} {m['probe']['width']}x{m['probe']['height']} {m['probe']['duration'] / 60:.1f} min")
    have = lambda p: "yes" if os.path.exists(P.path(p)) else "-"  # noqa: E731
    for k, p in (("audio", "cache/audio48k.wav"), ("face track", "analysis/face_src.json"), ("transcript", "transcript/tokens.json"),
                 ("candidates", "analysis/candidates.scored.json"), ("selection", "analysis/selection.json")):
        print(f"  {k:<11} {have(p)}")
    sel = load_json(P.path("analysis/selection.json"), {})
    if sel:
        print(f"  selection status: {sel.get('status')} ({len(sel.get('selected', []))} reels)")
    appr = load_json(P.path("approvals.json"), {}).get("reels", {})
    for rid in P.reel_ids():
        R = lambda *x: P.reel_dir(rid, *x)  # noqa: E731
        steps = [("cut", R("project", "assets", "plate.mp4")), ("build", R("project", "index.html")), ("assets", R("out", "cover.png")),
                 ("preview", None), ("final", P.path("deliverables", rid, "reel.mp4"))]
        flags = []
        for n, p in steps:
            if n == "preview":
                import glob
                flags.append(n if glob.glob(R("finals", "*(preview).mp4")) else "-")
            else:
                flags.append(n if os.path.exists(p) else "-")
        print(f"  {rid:<14} {' '.join(f'{x:<8}' for x in flags)} approval: {appr.get(rid, {}).get('status', '-')}")


# ------------------------------------------------------------------ V3: runtime-agnostic orchestration (rf/core)

def cmd_new(a):
    from .core.commands import new_cmd, next_cmd
    P = new_cmd(a.source, a.slug, a.mode, a.note)
    next_cmd(P)


def cmd_next(a):
    from .core.commands import next_cmd
    next_cmd(P_(a), a.json, a.limit)


def cmd_resume(a):
    from .core import state as S
    from .core.commands import latest_project, next_cmd, print_status
    a.project = a.project or latest_project()
    P = P_(a)
    gone = S.reconcile(P)
    for k in gone:
        print(f"  interrupted: {k} (its process is gone; it is not done and will run again)")
    print_status(P)
    print()
    next_cmd(P)


def cmd_submit(a):
    from .core.commands import submit_cmd
    submit_cmd(P_(a), a.kind, a.reel, a.role, a.file, a.resolves or (), a.model, a.note)


def cmd_compose(a):
    from .core.commands import compose_cmd
    compose_cmd(P_(a), a.reel)


def cmd_route(a):
    from .core.commands import route_cmd
    route_cmd(P_(a), a.reel)


def cmd_revise(a):
    from .core.commands import revise_cmd
    revise_cmd(P_(a), a.reel, a.aspect, a.note, a.permanent)


def cmd_reject(a):
    a.status, a.package, a.checkpoint, a.policy = "rejected", False, None, False
    cmd_approve(a)


def cmd_blocker(a):
    from .core.commands import blocker_cmd
    blocker_cmd(P_(a), a.reel, a.note)


def cmd_evidence(a):
    from .core.commands import evidence_cmd
    evidence_cmd(P_(a), a.reel, a.retranscribe, a.every)


def cmd_manifest(a):
    from .core.commands import manifest_cmd
    manifest_cmd(P_(a), a.reel)


def cmd_mode(a):
    from .core.commands import set_mode
    set_mode(P_(a), a.mode, a.note)


def cmd_migrate(a):
    from .core.commands import migrate_cmd
    migrate_cmd(P_(a), a.dry_run)


def cmd_deliver(a):
    from .core.commands import deliver_cmd
    deliver_cmd(P_(a))


def cmd_metrics(a):
    from .core.commands import metrics_cmd
    metrics_cmd(P_(a))


def cmd_adapters(a):
    from .core.adapters import check, generate
    if a.action == "generate":
        generate()
    else:
        errs = check()
        for e in errs:
            print("  DRIFT " + e)
        if errs:
            raise SystemExit(1)
        print("runtime adapters are in sync with agents/*.md and config/models.json")


def cmd_models(a):
    import json as _j
    from .core import runtime as RT
    print(_j.dumps(RT.models(), ensure_ascii=False, indent=1))
    print(f"this shell: {RT.detect()}")
    errs = RT.check_models()
    for e in errs:
        print("  ERROR " + e)
    if errs:
        raise SystemExit(1)


def cmd_prefs(a):
    from .common import ROOT, load_json, save_json
    from .core.commands import add_pref
    p = os.path.join(ROOT, "config", "preferences.json")
    if a.action == "add":
        add_pref(a.scope, " ".join(a.text))
    elif a.action == "remove":
        d = load_json(p)
        d["preferences"].pop(int(a.text[0]))
        save_json(p, d)
    for k, x in enumerate(load_json(p, {"preferences": []})["preferences"]):
        print(f"  [{k}] {x['scope']}: {x['text']}")


def cmd_validate(a):
    from .common import load_json
    from .core.schema import check
    d = load_json(a.file)
    errs = check(a.kind, d.get("data", d) if a.kind != "envelope" else d)
    for e in errs:
        print("  " + e)
    print(f"{a.file}: {'INVALID' if errs else 'valid'} against rf/{a.kind}@1")
    if errs:
        raise SystemExit(1)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rf", description=__doc__)
    ap.add_argument("--takeover", action="store_true", help="move a project another runtime is working on to this one")
    sp = ap.add_subparsers(dest="cmd", required=True)

    def sub(name, fn, help_, reel=False, project=True):
        p = sp.add_parser(name, help=help_)
        if project:
            p.add_argument("project", help="project slug (projects/<slug>) or path")
        if reel:
            p.add_argument("reel", help="reel id, e.g. r01-c07")
        p.set_defaults(fn=fn)
        return p

    p = sp.add_parser("init", help="register a source video (read only)")
    p.add_argument("source")
    p.add_argument("--slug")
    p.set_defaults(fn=cmd_init)
    sub("ingest", cmd_ingest, "probe, audio, analysis proxy, face track, contact sheet (cached)").add_argument("--force", action="store_true")
    p = sub("transcribe", cmd_transcribe, "MLX Whisper Large V3, once; tokens, sentences, digest.md, source.srt")
    p.add_argument("--import", dest="import_from", help="reuse an existing Large V3 transcript of this source (json)")
    p.add_argument("--force", action="store_true")
    sub("candidates", cmd_candidates, "validate + score analysis/candidates.json")
    p = sub("select", cmd_select, "propose up to N non-redundant reels from the scored candidates")
    p.add_argument("--max", type=int)
    p.add_argument("--min-score", type=float)
    p = sub("approve", cmd_approve, "record the USER's decision on the selection or a reel (their words, in chat)")
    p.add_argument("target", help="selection | <reel id>")
    p.add_argument("--status", default="approved", choices=["approved", "changes", "rejected"])
    p.add_argument("--note", default="")
    p.add_argument("--package", action="store_true", help="approve only the packaging (cover, title, caption) of a reel")
    p.add_argument("--checkpoint", choices=["narrative-approval", "visual-approval", "packaging-approval"], help="a collaborative-mode checkpoint")
    p.add_argument("--policy", action="store_true", help="the mode's automatic approval (refused where the mode has a user checkpoint)")
    sub("reels", cmd_reels, "scaffold reels/<id>/plan.json + words.md from the approved selection").add_argument("--only")
    sub("check", cmd_check, "normalise + check a reel's plan.json, its assets and its review state", reel=True)
    p = sub("words", cmd_words, "token-indexed words of any sentence range: rf words <slug> S120-S134 [S300-S310]")
    p.add_argument("ranges", nargs="+")
    p.add_argument("--context", type=int, default=0)
    p = sub("search", cmd_search, "sentences anywhere in the video containing all the words")
    p.add_argument("words", nargs="+")
    sub("packet", cmd_packet, "write reels/<rid>/review.packet.md for the independent reviewer", reel=True)
    p = sub("review", cmd_review, "score + record the reviewer's review.draft.json (or the USER's override)", reel=True)
    p.add_argument("--override", help="the user's own words: go ahead without a strong review")
    sub("batch", cmd_batch, "the reels as a collection: diversity of structure, tone, style, cover, hook; repeated takeaways")
    sub("capabilities", cmd_capabilities, "refresh docs/CAPABILITIES.md from the installed Ghost Editor (--search: query it)",
        project=False).add_argument("--search", nargs="+")
    p = sub("asset", cmd_asset, "external assets: search | get | add | check", reel=True)
    p.add_argument("action", choices=["search", "get", "add", "check"])
    p.add_argument("args", nargs="*")
    for f in ("beat", "source", "license", "author", "credit", "what"):
        p.add_argument("--" + f, default="")
    p = sub("captest", cmd_captest, "mixed Persian-English caption typography check (rendered in Chrome)", project=False)
    p.add_argument("--text", help="lines separated by |, words by spaces (default: a built-in mixed set)")
    p.add_argument("--png", help="save a strip of highlight states")
    p = sub("requests", cmd_requests, "the user's open per-part revision requests from the dashboard")
    p.add_argument("--done", type=int)
    sub("repackage", cmd_repackage, "new cover + caption (and into deliverables/) without rendering the video", reel=True)
    sub("cut", cmd_cut, "plate (face-aware 9:16 from the 4K source), voice, words, face", reel=True).add_argument("--force", action="store_true")
    sub("build", cmd_build, "the HyperFrames page (Persian brand builder on Ghost Editor) + lint", reel=True)
    sub("snap", cmd_snap, "snapshot every beat -> build/snaps/overview.jpg", reel=True)
    sub("assets", cmd_assets, "cover.png (Playwright), caption.txt, subtitles.srt", reel=True)
    sub("preview", cmd_preview, "720x1280 preview via finals.py (queued on the render semaphore)", reel=True)
    sub("prepare", cmd_prepare, "cut + build + snap + assets + preview: everything before the approval", reel=True).add_argument("--force", action="store_true")
    sub("render", cmd_render, "final render (refused without a current approval)", reel=True)
    sub("finish", cmd_finish, "final render + QA + deliverables (refused without a current approval)", reel=True)
    sub("qa", cmd_qa, "QA of deliverables/<reel>", reel=True)
    p = sub("dashboard", cmd_dashboard, "the local review dashboard (127.0.0.1)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--static", action="store_true", help="only write dashboard/index.html")
    sub("status", cmd_status, "pipeline status: project stages, every reel's stages, open revision requests").add_argument(
        "--engine", action="store_true", help="the engine's file-level view (pre-V3 status)")
    p = sp.add_parser("new", help="start a project: register the video (read only) and set the execution mode")
    p.add_argument("source")
    p.add_argument("--slug")
    p.add_argument("--mode", choices=["autonomous", "supervised", "collaborative"])
    p.add_argument("--note", default="", help="the user's words (required for autonomous)")
    p.set_defaults(fn=cmd_new)
    p = sub("next", cmd_next, "the next executable actions (delegations, tools, checkpoints), computed from the workspace")
    p.add_argument("--json", action="store_true")
    p.add_argument("--limit", type=int)
    p = sp.add_parser("resume", help="recover interrupted stages, show status and the next actions (default: the latest project)")
    p.add_argument("project", nargs="?")
    p.set_defaults(fn=cmd_resume)
    p = sub("submit", cmd_submit, "validate + store an agent's artifact as a new immutable version")
    p.add_argument("kind")
    p.add_argument("--reel")
    p.add_argument("--role", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--resolves", action="append")
    p.add_argument("--model")
    p.add_argument("--note", default="")
    sub("compose", cmd_compose, "merge reel-plan + visual-plan + publishing-plan into plan.json and check it", reel=True)
    sub("route", cmd_route, "route a critique / quality report's issues to the owning agents as revision requests", reel=True)
    p = sub("revise", cmd_revise, "a revision request in the user's words, routed to the owning agent (reel '-' = project)")
    p.add_argument("reel")
    p.add_argument("aspect", choices=["scenario", "hook", "visual", "scene", "subtitles", "title", "cover", "caption", "style", "asset", "production", "narrative", "other"])
    p.add_argument("note")
    p.add_argument("--permanent", action="store_true", help="the user said this is a standing preference")
    p = sub("reject", cmd_reject, "record the USER's rejection of a reel (or 'selection')")
    p.add_argument("target")
    p.add_argument("--note", default="")
    p = sub("blocker", cmd_blocker, "the producer cannot implement a creative decision reliably: tell the creative director", reel=True)
    p.add_argument("note")
    p = sub("evidence", cmd_evidence, "frames, contact sheet, audio stats, checks from the actual preview for the quality reviewer", reel=True)
    p.add_argument("--retranscribe", action="store_true")
    p.add_argument("--every", type=float, default=1.0)
    sub("manifest", cmd_manifest, "asset manifest from the asset registry and the creative director's requests", reel=True)
    p = sub("mode", cmd_mode, "set the execution mode")
    p.add_argument("mode", choices=["autonomous", "supervised", "collaborative"])
    p.add_argument("--note", default="")
    sub("migrate", cmd_migrate, "adopt a pre-V3 project (no re-render, plan.json untouched)").add_argument("--dry-run", action="store_true")
    sub("deliver", cmd_deliver, "deliverables/manifest.json + SUMMARY.md (complete vs incomplete reels)")
    sub("metrics", cmd_metrics, "durations, runtimes, retries, cache hits recorded in state.json")
    p = sub("adapters", cmd_adapters, "generate / check the Claude Code and Codex agent files from agents/*.md", project=False)
    p.add_argument("action", choices=["generate", "check"])
    sub("models", cmd_models, "the model profiles per runtime and role, checked", project=False)
    p = sub("prefs", cmd_prefs, "permanent user preferences (only what the user explicitly made a standing rule)", project=False)
    p.add_argument("action", choices=["list", "add", "remove"])
    p.add_argument("--scope", default="creative")
    p.add_argument("text", nargs="*")
    p = sub("validate", cmd_validate, "validate a JSON file against an artifact schema", project=False)
    p.add_argument("kind")
    p.add_argument("file")
    a = ap.parse_args(argv)
    from .core import state as _S
    _S.TAKEOVER["on"] = getattr(a, "takeover", False)
    if not hasattr(a, "force"):
        a.force = False
    a.fn(a)


if __name__ == "__main__":
    main()
