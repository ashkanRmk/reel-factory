"""The V3 commands (wired into bin/rf by rf/cli.py) and the hooks that make the existing engine commands record state."""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import time

from ..common import ROOT, Project, fmt_t, load_json, save_json, sig
from . import artifacts as A
from . import pipeline as PL
from . import state as S
from .policy import policy


# ------------------------------------------------------------------ hooks around the existing engine commands

def ingest_stage(P, fn):
    outs = ["cache/audio48k.wav", "cache/audio16k.wav", "analysis/face_src.json"]
    fp = PL.ingest_fp(P)
    if S.valid(P, "ingest", fp):
        print("ingest: cached (valid for this source)")
        S.bump(P, "cache", "hit")
        return
    S.bump(P, "cache", "miss")
    with S.stage(P, "ingest", fp, outs):
        fn()


def transcribe_stage(P, fn):
    outs = ["transcript/tokens.json", "transcript/sentences.json", "transcript/digest.md"]
    fp = PL.transcribe_fp(P)
    if S.valid(P, "transcribe", fp) and A.get(P, "source-index"):
        print("transcribe: cached (valid for this source, model and terms)")
        S.bump(P, "cache", "hit")
        return
    S.bump(P, "cache", "miss")
    with S.stage(P, "transcribe", fp, outs):
        fn()
    source_artifacts(P)


def source_artifacts(P):
    """source metadata, transcript and source index artifacts, from the cached engine outputs (word timestamps checked
    against rf/word-timestamps@1)"""
    from .schema import check
    from ..transcribe import load_sentences, load_tokens
    m = P.meta
    toks, sents = load_tokens(P), load_sentences(P)
    errs = check("word-timestamps", toks)
    if errs:
        raise SystemExit("transcript/tokens.json does not match rf/word-timestamps@1:\n  " + "\n  ".join(errs[:10]))
    A.submit(P, "source-metadata", {"source": m["source"], "source_sig": m["source_sig"], "fps": m["fps"],
                                    "probe": {k: m["probe"][k] for k in ("duration", "width", "height", "fps")}}, "tool", quiet=True)
    files = {f: S.file_hash(P.path(f)) for f in ("transcript/whisper.json", "transcript/tokens.json", "transcript/sentences.json",
                                               "transcript/digest.md") if os.path.exists(P.path(f))}
    t = P.cfg["transcribe"]
    A.submit(P, "transcript", {"model": t["model"], "language": t["language"], "files": files, "tokens": len(toks),
                               "sentences": len(sents), "duration": m["probe"]["duration"]}, "tool",
             inputs=[A.ref(P, "source-metadata")], quiet=True)
    paras = sum(1 for s in sents if s.get("pause_before", 0) >= P.cfg["analysis"]["paragraph_gap"])
    A.submit(P, "source-index", {"sentences": len(sents), "tokens": len(toks), "duration": m["probe"]["duration"],
                                 "digest": "transcript/digest.md", "paragraphs": paras, "search": f"rf search {P.slug} <words>"},
             "tool", inputs=[A.ref(P, "transcript")], quiet=True)


def select_stage(P, max_reels=None, min_score=None):
    """critic-gated selection: only scenarios the independent critic approved can be selected; the critic's scores
    (not the strategist's own) rank them"""
    from ..select import propose
    cp, cr = A.data(P, "content-plan"), A.data(P, "content-review")
    if not cp:
        return propose(P, max_reels, min_score)
    if not cr:
        raise SystemExit("no content review yet: the independent critic reviews the scenarios before anything is selected (rf next)")
    rev = {r["candidate"]: r for r in cr["reviews"]}
    data = json.loads(json.dumps(cp))
    for c in data["candidates"]:
        r = rev.get(c["id"])
        if r and r.get("scores"):
            c["self_scores"] = c.get("scores")
            c["scores"] = {**(c.get("scores") or {}), **r["scores"]}
    save_json(P.path("analysis/candidates.json"), data)
    exclude = {cid: f"critic: {r['decision']} ({'; '.join(r.get('weaknesses', [])[:2])})" for cid, r in rev.items() if r["decision"] != "approve"}
    out = propose(P, max_reels, min_score, exclude=exclude)
    if not PL.checkpoint_on(P, "scenario-approval"):
        out["status"] = "approved"
        save_json(P.path("analysis/selection.json"), out)
    sel = {"status": out["status"], "selected": [{k: s.get(k) for k in ("id", "order", "score", "duration", "title", "topic") if s.get(k) is not None}
                                                 for s in out["selected"]],
           "rejected": out["rejected"], "notes": out.get("notes", ""), "review_version": A.head_version(P, "content-review")}
    A.submit(P, "selection", sel, "tool", inputs=[A.ref(P, "content-plan"), A.ref(P, "content-review")], quiet=True)
    S.record_done(P, "selection", sig("selection", A.fp(P, "content-plan"), A.fp(P, "content-review")), ["analysis/selection.json"])
    if out["status"] == "approved":
        PL.record_approval(P, "scenario-approval", "selection", A.fp(P, "selection"), "approved", "policy",
                           f"autonomous mode: {P.meta.get('mode_note', '')}", ids=[s["id"] for s in out["selected"]])
    return out


def reels_stage(P, made):
    """every scaffolded reel gets its reel-plan v1 (derived from the approved scenario by the tool)"""
    from .compose import mapping, split
    for rid in made:
        if A.get(P, "reel-plan", rid) or os.path.exists(P.reel_dir(rid, "legacy-plan.json")):
            continue
        plan = load_json(P.reel_dir(rid, "plan.json"))
        rp, _, _ = split(plan)
        rp["status"] = "scaffold"
        rp["mapping"] = mapping(P, rp["segments"], rp["roles"])
        rp["story"] = {**{k: "" for k in ("structure", "purpose", "audience", "takeaway", "promise", "delivers")}, **(rp.get("story") or {})}
        rp["hooks"] = rp.get("hooks") or {"options": [], "chosen": 0}
        A.submit(P, "reel-plan", rp, "tool", rid, inputs=PL.inputs_for(P, "reel-plan", rid, rp), quiet=True)


def v3_reel(P, rid):
    return bool(A.get(P, "reel-plan", rid))


def compose_cmd(P, rid, quiet=False):
    from ..assets import check as asset_check
    from ..reels import check_plan, normalize_plan_text
    from .compose import compose
    legacy = not v3_reel(P, rid) and os.path.exists(P.reel_dir(rid, "legacy-plan.json"))
    if not v3_reel(P, rid) and not legacy:
        raise SystemExit(f"{rid}: no reel-plan artifact and no legacy-plan.json (rf reels / rf migrate)")
    missing = [] if legacy else [k for k in ("visual-plan", "publishing-plan") if not A.get(P, k, rid)]
    if missing:
        raise SystemExit(f"{rid}: cannot compose without {', '.join(missing)} (rf next)")
    plan, changed = compose(P, rid)
    normalize_plan_text(P, rid)
    plan, warns = check_plan(P, rid, quiet=quiet)
    errs, _ = asset_check(P, rid, quiet=True)
    if errs:
        asset_check(P, rid)
        raise SystemExit(f"{rid}: asset errors after compose")
    if not A.get(P, "asset-manifest", rid):
        manifest_cmd(P, rid, quiet=True)
    from ..reels import plan_hash
    print(f"{rid}: plan.json composed from reel-plan v{A.head_version(P, 'reel-plan', rid)}, visual-plan v{A.head_version(P, 'visual-plan', rid)}, "
          f"publishing-plan v{A.head_version(P, 'publishing-plan', rid)} -> video {plan_hash(plan)}{'' if changed else ' (unchanged)'}")


def stale_compose_guard(P, rid):
    if v3_reel(P, rid) or os.path.exists(P.reel_dir(rid, "legacy-plan.json")):
        from .compose import compose
        _, changed = compose(P, rid, write=False)
        if changed:
            raise SystemExit(f"{rid}: the plans changed since plan.json was composed: `rf compose {P.slug} {rid}`, then the review (rf next)")


def prepare_stage(P, rid, fn):
    stale_compose_guard(P, rid)
    fp = PL.video_fp(P, rid)
    from ..deliver import finals_name
    outs = [os.path.relpath(P.reel_dir(rid, "finals", f"{finals_name(P, rid)} (preview).mp4"), P.dir),
            os.path.relpath(P.reel_dir(rid, "project", "index.html"), P.dir)]
    with S.stage(P, f"{rid}:production", fp, outs):
        fn()
    render_report(P, rid, "preview")
    from ..reels import package_hash
    S.record_done(P, f"{rid}:package-out", package_hash(load_json(P.reel_dir(rid, "plan.json"))))


def finish_stage(P, rid, fn):
    stale_compose_guard(P, rid)
    fp = PL.video_fp(P, rid)
    with S.stage(P, f"{rid}:final", fp, [f"deliverables/{rid}/reel.mp4", f"deliverables/{rid}/cover.png", f"deliverables/{rid}/title.txt",
                                          f"deliverables/{rid}/caption.txt", f"deliverables/{rid}/subtitles.srt", f"deliverables/{rid}/analysis.json"]):
        fn()
        qa = load_json(P.reel_dir(rid, "out", "qa.json"), {})
        if qa.get("status") == "fail" or any(c.get("status") == "fail" for c in qa.get("checks", [])):
            raise SystemExit(f"{rid}: final technical QA failed (reels/{rid}/out/qa.json): not delivered")
    render_report(P, rid, "final")
    from ..reels import package_hash
    S.record_done(P, f"{rid}:package", package_hash(load_json(P.reel_dir(rid, "plan.json"))), [f"deliverables/{rid}/cover.png"])


def repackage_stage(P, rid, fn):
    stale_compose_guard(P, rid)
    fn()
    from ..reels import package_hash
    S.record_done(P, f"{rid}:package-out", package_hash(load_json(P.reel_dir(rid, "plan.json"))), [f"reels/{rid}/out/cover.png"])
    if os.path.exists(P.path("deliverables", rid, "reel.mp4")):
        S.record_done(P, f"{rid}:package", package_hash(load_json(P.reel_dir(rid, "plan.json"))), [f"deliverables/{rid}/cover.png"])


# ------------------------------------------------------------------ reports written by tools

def ffprobe(f):
    from ..qa import probe
    v, a, dur, fps = probe(f)
    return {"width": v.get("width"), "height": v.get("height"), "fps": round(fps, 3), "duration": round(dur, 3), "vcodec": v.get("codec_name"),
            "pix_fmt": v.get("pix_fmt"), "acodec": a.get("codec_name"), "sample_rate": a.get("sample_rate")}


def render_report(P, rid, kind):
    from ..deliver import finals_name
    if kind == "preview":
        files = {"preview": P.reel_dir(rid, "finals", f"{finals_name(P, rid)} (preview).mp4"), "cover": P.reel_dir(rid, "out", "cover.png")}
    else:
        files = {f.split(".")[0]: P.path("deliverables", rid, f) for f in ("reel.mp4", "cover.png", "subtitles.srt", "caption.txt", "title.txt")}
    outs = {k: {"path": os.path.relpath(p, P.dir), "sha1": S.file_hash(p), "bytes": os.path.getsize(p)} for k, p in files.items() if os.path.exists(p)}
    bplan = load_json(P.reel_dir(rid, "project", "build", "plan.json"), {})
    sub = load_json(P.reel_dir(rid, "project", "build", "subcheck.json"), {})
    qa = load_json(P.reel_dir(rid, "out", "qa.json"), {})
    checks = {"caption_check": sub.get("status") or ("fail" if sub.get("errors") else "pass" if sub else "n/a")}
    if kind == "final":
        checks["qa"] = qa.get("status") or "n/a"
    main = files.get("preview") or files.get("reel")
    metrics = dict(bplan.get("metrics") or {})
    if main and os.path.exists(main):
        metrics["media"] = ffprobe(main)
    st = S.read(P)["stages"].get(f"{rid}:{'production' if kind == 'preview' else 'final'}", {})
    warns = [w for w in (sub.get("warnings") or []) if isinstance(w, str)]
    status = "fail" if "fail" in checks.values() else ("warn" if warns else "ok")
    A.submit(P, "render-report", {"kind": kind, "outputs": outs, "metrics": metrics, "checks": checks, "warnings": warns, "status": status,
                                  "durations": {"seconds": st.get("seconds")}, "video_fp": PL.video_fp(P, rid)}, "tool", rid, quiet=True)


def manifest_cmd(P, rid, quiet=False):
    """asset-manifest from the reel's asset registry (assets.json) and the creative director's requests"""
    reg = load_json(P.reel_dir(rid, "assets.json"), {"assets": []}).get("assets", [])
    lic_attr = set(P.cfg["assets"]["licenses_attribution"])
    assets = []
    for a in reg:
        f = P.reel_dir(rid, a["file"]) if not os.path.isabs(a["file"]) else a["file"]
        assets.append({"file": a["file"], "source": a.get("source") or "-", "license": a.get("license") or "-",
                       "sha1": a.get("sha1") or (S.file_hash(f) if os.path.exists(f) else "-"), "author": a.get("author", ""),
                       "credit": a.get("credit", ""), "what": a.get("what", ""), "beat": a.get("beat", ""), "request": a.get("request", ""),
                       "attribution_required": a.get("license") in lic_attr})
    reqs = (A.data(P, "asset-requests", rid) or {}).get("requests", [])
    covered = {a["request"] for a in assets if a["request"]} | {a["beat"] for a in assets if a["beat"]}
    unresolved = [{"request": r["id"], "why": "not fetched yet or no licensable match (producer: rf asset ... --what <request id>)"}
                  for r in reqs if r["id"] not in covered and r.get("beat") not in covered]
    d = {"assets": assets, "unresolved": unresolved, "credits": [a["credit"] or a["author"] for a in assets if a["attribution_required"]]}
    A.submit(P, "asset-manifest", d, "tool", rid, inputs=PL.inputs_for(P, "asset-manifest", rid), quiet=quiet)
    if not quiet:
        print(f"{rid}: {len(assets)} asset(s), {len(unresolved)} unresolved request(s)")


# ------------------------------------------------------------------ submit / route / blocker / revise

def submit_cmd(P, kind, rid, role, file, resolves=(), model=None, note=""):
    d = load_json(file)
    if isinstance(d, dict) and "data" in d and "schema" in d:
        d = d["data"]
    if kind == "reel-plan":
        from .compose import mapping
        d["mapping"] = mapping(P, d.get("segments", []), d.get("roles") or [])
        d.setdefault("captions_fixes", {})
        d["status"] = "final"
        prev = A.data(P, "reel-plan", rid) or {}
        for k in ("id", "candidate", "order"):
            d.setdefault(k, prev.get(k))
    if kind == "content-plan":
        _check_candidates(P, d)
    inputs = PL.inputs_for(P, kind, rid, d)
    env = A.submit(P, kind, d, role, rid, inputs=inputs, model=model, resolves=resolves, note=note)
    if kind == "content-review":
        S.bump(P, "content_rounds", A.fp(P, "source-index"))
    if kind == "quality-report" and d["status"] == "revise":
        S.bump(P, "quality_rounds", rid)
    for q in resolves:
        PL.close_request(P, q, by=f"{kind} v{env['meta']['version']}")
    if kind == "reel-plan":
        _words_md(P, rid, d)
    return env


def _check_candidates(P, d):
    """the engine's own candidate checks (sentence ranges, reuse, durations) on a draft content plan, without touching the
    current analysis/ files when it fails"""
    from ..select import validate
    p = P.path("analysis/candidates.json")
    keep = open(p, "rb").read() if os.path.exists(p) else None
    keep_scored = P.path("analysis/candidates.scored.json")
    ks = open(keep_scored, "rb").read() if os.path.exists(keep_scored) else None
    probe = json.loads(json.dumps(d))
    for c in probe["candidates"]:
        c.setdefault("scores", {k: 7 for k in P.cfg["quality"]["rubric"]})
    save_json(p, probe)
    try:
        validate(P)
    except SystemExit:
        for path, b in ((p, keep), (keep_scored, ks)):
            if b is None:
                os.path.exists(path) and os.remove(path)
            else:
                open(path, "wb").write(b)
        raise


def _words_md(P, rid, rp):
    from ..reels import words_md
    from ..transcribe import load_sentences, load_tokens
    words_md(P, rid, rp["segments"], load_tokens(P), load_sentences(P), rp.get("roles"))


def route_cmd(P, rid):
    """turn the latest critique or quality report of a reel into routed revision requests (one per owner)"""
    pol = policy(P)
    made = []
    qr = A.get(P, "quality-report", rid)
    rev = load_json(P.reel_dir(rid, "review.json"), {"rounds": []}).get("rounds", [])
    from ..quality import state as review_state
    if rev and not review_state(P, rid)["ok"] and rev[-1]["decision"] in ("revise", "rewrite"):
        r = rev[-1]
        by = {}
        for i in r.get("issues", []):
            stage = pol["routing"]["plan_review_issue_kinds"].get(i["kind"], "narrative")
            by.setdefault(stage, []).append(f"[{i['severity']}] {i['kind']} at {i.get('where', '-')}: {i.get('problem', '')} -> {i['fix']}")
        aspect = {"narrative": "narrative", "visual": "visual", "publishing": "title"}
        for stage, lines in by.items():
            made.append(PL.add_request(P, rid, aspect[stage], f"pre-production review round {r['round']} ({r['score']}): " + " | ".join(lines),
                                       "content-critic", "plan-review"))
    elif qr and PL.fresh(P, "quality-report", rid) and qr["data"]["status"] == "revise":
        by = {}
        for i in qr["data"]["issues"]:
            by.setdefault(i["stage"], []).append(f"[{i['severity']}] {i['component']}{' @' + i['at'] if i.get('at') else ''}: {i['problem']} -> {i['fix']} (evidence: {i['evidence']})")
        aspect = {"narrative": "narrative", "content-plan": "narrative", "visual": "visual", "assets": "asset", "production": "production",
                  "subtitles": "subtitles", "publishing": "cover"}
        for stage, lines in by.items():
            made.append(PL.add_request(P, rid, aspect[stage], f"quality review v{qr['meta']['version']}: " + " | ".join(lines),
                                       "quality-reviewer", "quality-review"))
    for r in made:
        print(f"  {r['id']} -> {r['route']['role']} ({r['route']['stage']}): {r['note'][:160]}")
    if not made:
        print(f"{rid}: nothing to route")
    return made


def revise_cmd(P, rid, aspect, note, permanent=False, by="user"):
    rid = None if rid in ("-", "", None) else rid
    r = PL.add_request(P, rid, aspect, note, by, "chat", permanent)
    if permanent:
        add_pref(aspect, note, by)
    print(f"{r['id']}: {aspect} -> {r['route']['role']} ({r['route']['stage']}){' + saved as a permanent preference' if permanent else ''}")
    return r


def blocker_cmd(P, rid, note):
    r = PL.add_request(P, rid, "visual", f"producer blocker: {note}", "video-producer", "production")
    print(f"{r['id']}: blocker sent to the creative director")


# ------------------------------------------------------------------ approvals

def approve_hook(P, target, status, note, package=False, checkpoint=None, policy_=False):
    """the V3 record of a user decision (approvals/), next to the engine's approvals.json gate"""
    by = "policy" if policy_ else "user"
    if target == "selection":
        fp = A.fp(P, "selection") or A.data_hash(load_json(P.path("analysis/selection.json"), {}).get("selected", []))
        ids = [s["id"] for s in load_json(P.path("analysis/selection.json"), {}).get("selected", [])]
        PL.record_approval(P, "scenario-approval", "selection", fp, status, by, note, ids=ids)
        return
    rid = target
    if checkpoint in ("narrative-approval", "visual-approval", "packaging-approval") and not package:
        kind = {"narrative-approval": "reel-plan", "visual-approval": "visual-plan", "packaging-approval": "publishing-plan"}[checkpoint]
        PL.record_approval(P, checkpoint, kind, A.fp(P, kind, rid) or "-", status, by, note, rid)
        return True
    from ..reels import package_hash, plan_hash
    plan = load_json(P.reel_dir(rid, "plan.json"))
    if package:
        PL.record_approval(P, "packaging-approval", "package", package_hash(plan), status, by, note, rid)
    else:
        PL.record_approval(P, "preview-approval", "video", sig(plan_hash(plan), package_hash(plan)), status, by, note, rid)


# ------------------------------------------------------------------ evidence for the quality reviewer

def evidence_cmd(P, rid, retranscribe=False, every=1.0):
    """frames sampled from the ACTUAL preview, a contact sheet, audio loudness, media metadata, the caption check,
    optionally a re-transcription compared with the planned words -> reels/<rid>/evidence/index.json"""
    from ..deliver import finals_name
    from ..qa import loudness
    pv = P.reel_dir(rid, "finals", f"{finals_name(P, rid)} (preview).mp4")
    final = P.path("deliverables", rid, "reel.mp4")
    vfp = PL.video_fp(P, rid)
    final_ok = S.valid(P, f"{rid}:final", vfp) or S.read(P).get("legacy", {}).get("finals", {}).get(rid) == vfp
    media = final if os.path.exists(final) and final_ok else pv
    if not os.path.exists(media):
        raise SystemExit(f"{rid}: no preview to inspect: rf prepare first")
    d = P.reel_dir(rid, "evidence")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "frames"))
    meta = ffprobe(media)
    subprocess.run(["ffmpeg", "-v", "error", "-i", media, "-vf", f"fps=1/{every},scale=360:-2", os.path.join(d, "frames", "f%04d.jpg")], check=True)
    n = len(glob.glob(os.path.join(d, "frames", "*.jpg")))
    cols = 6
    subprocess.run(["ffmpeg", "-v", "error", "-i", media, "-vf", f"fps=1/{max(every, meta['duration'] / 30)},scale=240:-2,tile={cols}x{-(-min(30, n) // cols)}",
                    "-frames:v", "1", os.path.join(d, "contact-sheet.jpg")], check=True)
    I, TP = loudness(media)
    sil = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", media, "-af", "silencedetect=n=-45dB:d=0.7", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    silences = [float(x) for x in __import__("re").findall(r"silence_duration: ([\d.]+)", sil)]
    idx = {"media": os.path.relpath(media, P.dir), "is_final": media == final, "metadata": meta,
           "frames": {"dir": "evidence/frames", "count": n, "every_seconds": every},
           "contact_sheet": "evidence/contact-sheet.jpg", "cover": f"reels/{rid}/out/cover.png",
           "audio": {"integrated_lufs": I, "true_peak_dbfs": TP, "silences_over_0.7s": len(silences), "longest_silence": max(silences or [0])},
           "caption_check": load_json(P.reel_dir(rid, "project", "build", "subcheck.json"), None),
           "build_metrics": load_json(P.reel_dir(rid, "project", "build", "plan.json"), {}).get("metrics"),
           "qa": load_json(P.reel_dir(rid, "out", "qa.json"), None), "snapshots": f"reels/{rid}/project/build/snaps/overview.jpg",
           "not_covered": ["motion between sampled frames", "audio by ear (only loudness / silence statistics)"]}
    if retranscribe:
        idx["retranscription"] = _retranscribe(P, rid, media, d)
        idx["not_covered"] = idx["not_covered"][:1] + ["audio by ear (only loudness, silences and a re-transcription)"]
    save_json(os.path.join(d, "index.json"), idx)
    print(f"{rid}: evidence -> reels/{rid}/evidence/ ({n} frames every {every:g} s, contact sheet, {I} LUFS, "
          f"{'re-transcribed, ' if retranscribe else ''}from {'the final' if idx['is_final'] else 'the preview'})")
    return idx


def _retranscribe(P, rid, media, d):
    import difflib
    wav = os.path.join(d, "audio16k.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", media, "-ac", "1", "-ar", "16000", wav], check=True)
    import mlx_whisper
    r = mlx_whisper.transcribe(wav, path_or_hf_repo=P.cfg["transcribe"]["model"], language=P.cfg["transcribe"]["language"], word_timestamps=False)
    heard = r.get("text", "").split()
    from .. import persian as fa
    words = load_json(P.reel_dir(rid, "out", "subtitles.words.json"), {}).get("words", [])
    planned = [w["w"] for w in words]
    if not planned:   # pre-V3 reels: the delivered SRT is the planned text
        import re as _re
        srt = P.reel_dir(rid, "out", "subtitles.srt")
        if os.path.exists(srt):
            planned = [w for line in open(srt, encoding="utf-8").read().splitlines()
                       if line.strip() and not line.strip().isdigit() and "-->" not in line for w in _re.sub("[\u200f\u200e]", "", line).split()]
    norm = lambda xs: [fa.strip_punct(fa.normalize_text(x)) for x in xs]  # noqa: E731
    ratio = difflib.SequenceMatcher(None, norm(planned), norm(heard)).ratio()
    open(os.path.join(d, "retranscript.txt"), "w", encoding="utf-8").write(r.get("text", ""))
    os.remove(wav)
    return {"text": "evidence/retranscript.txt", "words_heard": len(heard), "words_planned": len(planned), "similarity": round(ratio, 3)}


# ------------------------------------------------------------------ project-level commands

def new_cmd(source, slug=None, mode=None, note=""):
    from ..ingest import init
    init(source, slug)
    slug = slug or os.path.splitext(os.path.basename(source))[0]
    P = Project(slug)
    set_mode(P, mode or policy()["default_mode"], note)
    return P


def set_mode(P, mode, note=""):
    if mode not in ("autonomous", "supervised", "collaborative"):
        raise SystemExit("mode: autonomous | supervised | collaborative")
    if mode == "autonomous" and not note:
        raise SystemExit("autonomous mode skips the approval checkpoints: record the user's own words with --note")
    m = load_json(P.path("project.json"))
    m.update(mode=mode, mode_note=note)
    save_json(P.path("project.json"), m)
    with S.mutate(P) as st:
        st["mode"], st["mode_note"] = mode, note
        st["history"].append({"at": S.now(), "event": "mode", "mode": mode, "note": note})
    print(f"{P.slug}: {mode} mode" + (f" («{note}»)" if note else ""))


def latest_project():
    from ..common import config
    d = os.path.join(ROOT, config()["projects_dir"])
    cands = [x for x in os.listdir(d) if os.path.exists(os.path.join(d, x, "project.json"))] if os.path.isdir(d) else []
    if not cands:
        raise SystemExit("no projects yet: rf new <video>")

    def t(x):
        p = os.path.join(d, x, "state.json")
        return os.path.getmtime(p) if os.path.exists(p) else os.path.getmtime(os.path.join(d, x, "project.json"))
    return max(cands, key=t)


def print_status(P):
    st = S.read(P)
    print(f"{P.slug}: mode {PL.mode(P)}; lease {(st.get('lease') or {}).get('runtime', '-')} (last change {(st.get('lease') or {}).get('at', '-')})")
    for stage, status, detail in PL.project_status(P, st):
        print(f"  {stage:<18} {status:<8} {detail}")
    for rid in P.reel_ids():
        rs = PL.reel_status(P, rid, st)
        cur = next(((s, x, d) for s, x, d in rs if x != "done"), None)
        line = " ".join(s if x == "done" else f"[{s}:{x}]" for s, x, d in rs)
        print(f"  {rid:<14} {'DELIVERED' if cur is None else cur[0] + ' ' + cur[1]:<26} {line}" + (f"  ({cur[2]})" if cur and cur[2] else ""))
    reqs = PL.requests(P)
    if reqs:
        print("  open revision requests:")
        for r in reqs:
            print(f"    {r['id']} {r.get('reel') or '-'} {r['aspect']} -> {r['route']['role']}: {r['note'][:100]}")


def next_cmd(P, as_json=False, limit=None):
    acts = PL.next_actions(P, limit)
    if as_json:
        print(json.dumps(acts, ensure_ascii=False, indent=1))
        return acts
    for k, a in enumerate(acts, 1):
        t = a["type"]
        head = f"{k}. [{t}] {a.get('stage', a.get('checkpoint', ''))} {a.get('reel') or ''}".rstrip()
        print(head + f": {a.get('why', a.get('ask', ''))}")
        if t == "delegate":
            print(f"   agent: {a['role']} (Claude Code: rf-{a['role']} / Codex: {a['role']}), fresh context")
            print(f"   context: {a['context']}")
            if a.get("submit"):
                print(f"   output: {a['draft']}\n   then: {a['submit']}")
            if a.get("note"):
                print(f"   {a['note']}")
        elif t in ("tool", "done"):
            print(f"   run: {a['command']}")
        elif t == "checkpoint":
            print(f"   ask the user: {a['ask']}\n   dashboard: {a['dashboard']}\n   record their words: {a['record']}")
    return acts


def deliver_cmd(P):
    """deliverables/manifest.json + deliverables/SUMMARY.md: what is complete, what is not, and why"""
    st = S.read(P)
    rows = []
    for rid in P.reel_ids():
        rs = PL.reel_status(P, rid, st)
        cur = next(((s, x, d) for s, x, d in rs if x != "done"), None)
        d = P.path("deliverables", rid)
        files = sorted(os.listdir(d)) if os.path.isdir(d) else []
        an = load_json(os.path.join(d, "analysis.json"), {})
        qr = A.data(P, "quality-report", rid)
        rows.append({"reel": rid, "status": "delivered" if cur is None else ("incomplete" if not files else "stale"),
                     "pending": None if cur is None else {"stage": cur[0], "status": cur[1], "detail": cur[2]},
                     "title": (open(os.path.join(d, "title.txt"), encoding="utf-8").read().strip() if "title.txt" in files else an.get("title")),
                     "files": {f: S.file_hash(os.path.join(d, f)) for f in files},
                     "quality": qr and {"status": qr["status"], "unverified": qr["unverified"]},
                     "qa": (an.get("qa") or {}).get("status")})
    man = {"project": P.slug, "source": P.source, "generated": S.now(), "mode": PL.mode(P), "reels": rows,
           "published": False, "note": "Nothing was published, uploaded or scheduled."}
    save_json(P.path("deliverables", "manifest.json"), man)
    L = [f"# {P.slug}: production summary", "", f"Source: {P.source}. Mode: {PL.mode(P)}. Generated {man['generated']}. Nothing was published.", ""]
    for r in rows:
        L.append(f"- **{r['reel']}** {r['status'].upper()}" + (f": waits on {r['pending']['stage']} ({r['pending']['status']}) {r['pending']['detail']}" if r["pending"] else "")
                 + (f" — «{r['title']}»" if r["title"] else ""))
        if r["quality"] and r["quality"]["unverified"]:
            L.append(f"  - not verified by the quality review: {'; '.join(r['quality']['unverified'])}")
    m = st.get("metrics", {})
    L += ["", "## Metrics", f"- cache hits {m.get('cache', {}).get('hit', 0)}, misses {m.get('cache', {}).get('miss', 0)}"]
    for k, v in st["stages"].items():
        if v.get("seconds"):
            L.append(f"- {k}: {v['seconds']} s on {v.get('runtime')}")
    L.append("- token usage: not recorded (neither runtime exposes it to the pipeline's tools)")
    open(P.path("deliverables", "SUMMARY.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"deliverables/manifest.json + SUMMARY.md: {sum(r['status'] == 'delivered' for r in rows)} delivered, "
          f"{sum(r['status'] != 'delivered' for r in rows)} not")
    return man


# ------------------------------------------------------------------ preferences

def add_pref(scope, text, by="user"):
    p = os.path.join(ROOT, "config", "preferences.json")
    d = load_json(p, {"_comment": "Permanent preferences the USER explicitly approved as standing rules (rf prefs). One-off revisions are NOT stored here.", "preferences": []})
    d["preferences"].append({"scope": scope, "text": text, "by": by, "at": S.now()})
    save_json(p, d)


# ------------------------------------------------------------------ migration of pre-V3 projects

def pin_pre_split(a, plan):
    """an approval recorded before the video / package split covers this exact plan, video and packaging together:
    pin both halves, so a later cover / title change re-opens only the packaging, never the video"""
    from ..reels import approval_current, package_hash, plan_hash
    if a.get("status") != "approved" or a.get("package_hash") is not None or not approval_current(a, plan):
        return False
    a.update(pre_split_hash=a.get("plan_hash"), plan_hash=plan_hash(plan), package_hash=package_hash(plan))
    return True


def migrate_cmd(P, dry=False):
    """adopt a pre-V3 project without re-running anything: source artifacts, stage records for what exists (with
    fingerprints of the current inputs), a legacy-plan.json base per reel plus V3 artifacts where the plan fits the
    contracts, the user's recorded approvals as approval records (a pre-split approval of the current plan is pinned
    to its video and packaging halves). Never changes plan.json or a render."""
    from ..reels import package_hash, plan_hash
    from ..render import file_hash
    from .compose import compose, mapping, split
    report = []
    if not dry:
        S.record_done(P, "ingest", PL.ingest_fp(P), ["cache/audio48k.wav", "cache/audio16k.wav", "analysis/face_src.json"], "migrated")
        S.record_done(P, "transcribe", PL.transcribe_fp(P), ["transcript/tokens.json", "transcript/sentences.json", "transcript/digest.md"], "migrated")
        source_artifacts(P)
    appr = load_json(P.path("approvals.json"), {"reels": {}})
    appr_changed = False
    legacy = {"content": True, "finals": {}, "packages": {}, "reviews_waived": {}, "quality_waived": {}}
    for rid in P.reel_ids():
        plan = load_json(P.reel_dir(rid, "plan.json"))
        rp, vp, pp = split(plan)
        rp["mapping"] = mapping(P, rp["segments"] or [], rp["roles"])
        ok = not A.schema_errors("reel-plan", rp) and not A.schema_errors("publishing-plan", pp) and vp.get("direction")
        kind = "v3 artifacts" if ok else "legacy-plan.json"
        if not dry:
            if not os.path.exists(P.reel_dir(rid, "legacy-plan.json")):
                save_json(P.reel_dir(rid, "legacy-plan.json"), plan)
            if ok:
                A.submit(P, "reel-plan", rp, "legacy-import", rid, inputs=PL.inputs_for(P, "reel-plan", rid, rp), quiet=True)
                A.submit(P, "visual-plan", vp, "legacy-import", rid, inputs=PL.inputs_for(P, "visual-plan", rid, vp), quiet=True)
                A.submit(P, "asset-requests", {"requests": []}, "legacy-import", rid, inputs=PL.inputs_for(P, "asset-requests", rid), quiet=True)
                A.submit(P, "publishing-plan", pp, "legacy-import", rid, inputs=PL.inputs_for(P, "publishing-plan", rid), quiet=True)
                c2, _ = compose(P, rid, write=False)
                assert plan_hash(c2) == plan_hash(plan) and package_hash(c2) == package_hash(plan), f"{rid}: compose would change the reel"
        a = appr.get("reels", {}).get(rid, {})
        vfp = None
        if not dry:
            manifest_cmd(P, rid, quiet=True)
            vfp = PL.video_fp(P, rid)
        from ..deliver import finals_name
        pv = P.reel_dir(rid, "finals", f"{finals_name(P, rid)} (preview).mp4")
        idx = P.reel_dir(rid, "project", "index.html")
        if not dry and pin_pre_split(a, plan):
            appr_changed = True
        if a.get("status") == "approved" and os.path.exists(pv) and not dry:
            S.record_done(P, f"{rid}:production", vfp, [os.path.relpath(pv, P.dir), os.path.relpath(idx, P.dir)], "migrated")
            legacy["reviews_waived"][rid] = plan_hash(plan)
            legacy["quality_waived"][rid] = vfp
            if os.path.exists(P.path("deliverables", rid, "reel.mp4")):
                legacy["finals"][rid] = vfp
                legacy["packages"][rid] = package_hash(plan)
            render_report(P, rid, "preview")
            PL.record_approval(P, "preview-approval", "video", sig(plan_hash(plan), package_hash(plan)), "approved", "user",
                               f"migrated from approvals.json: {a.get('note', '')}", rid)
        report.append(f"  {rid}: {kind}; approval {a.get('status', '-')}; preview {'yes' if os.path.exists(pv) else '-'}; "
                      f"final {'yes' if os.path.exists(P.path('deliverables', rid, 'reel.mp4')) else '-'}")
    if not dry:
        if appr_changed:
            save_json(P.path("approvals.json"), appr)
        with S.mutate(P) as st:
            st["legacy"] = legacy
            st["mode"] = PL.mode(P)
        sel = appr.get("selection")
        if sel and sel.get("status") == "approved":
            PL.record_approval(P, "scenario-approval", "selection",
                               A.data_hash(load_json(P.path("analysis/selection.json"), {}).get("selected", [])), "approved", "user",
                               f"migrated: {sel.get('note', '')}", ids=sel.get("ids"))
    print("\n".join(report))
    print(f"{P.slug}: {'would migrate' if dry else 'migrated'} {len(report)} reel(s); nothing re-rendered, plan.json untouched")


def metrics_cmd(P):
    st = S.read(P)
    print(json.dumps({"metrics": st["metrics"], "stages": {k: {x: v.get(x) for x in ("status", "seconds", "runtime", "attempts")}
                                                           for k, v in st["stages"].items()}}, ensure_ascii=False, indent=1))
