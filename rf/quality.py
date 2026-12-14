"""Creative quality: an independent review of every reel's scenario BEFORE anything is cut or rendered, the weighted
rubric (config quality.rubric, 0-100), hard gates that no score overrides, a bounded number of revision rounds, and a
batch-level diversity check.

Flow (SKILL.md):
  rf packet <slug> <rid>   -> reels/<rid>/review.packet.md: everything a reviewer needs, nothing more (the reel's own
                             words in narrative order with source times, story, hooks, titles, style, beats, cover,
                             caption, the plan check's warnings). A FRESH reviewer reads only this.
  reviewer (a separate Opus subagent, templates/briefs/critique.md) -> reels/<rid>/review.draft.json
  rf review <slug> <rid>   -> validates the draft, scores it, decides, appends it to reels/<rid>/review.json
  decision: blocked (a hard gate failed) | strong (>= quality.strong, no major issue) | revise | rewrite
            | user-decision (max_rounds used without reaching strong)
  rf cut / prepare refuse unless the latest round is `strong` for the CURRENT video plan (or the user overrode it).
"""
from __future__ import annotations

import os
import time

from . import persian as fa
from .common import Project, fmt_t, load_json, save_json
from .transcribe import load_sentences, load_tokens


def packet(P: Project, rid):
    from .reels import check_plan, display_tokens, package_hash, plan_hash
    plan, warns = check_plan(P, rid, quiet=True)
    toks, sents = load_tokens(P), load_sentences(P)
    roles = plan.get("roles") or []
    L = [f"# Review packet: {rid}", "",
         "You are the independent reviewer. You did not write this reel. Challenge it (templates/briefs/critique.md).", "",
         f"video hash {plan_hash(plan)}, package hash {package_hash(plan)}", ""]
    st = plan.get("story", {})
    L += ["## Story", *[f"- {k}: {st.get(k)}" for k in ("structure", "purpose", "audience", "tone", "takeaway", "promise", "delivers")]]
    for th in st.get("threads", []):
        L.append(f"- thread: opened «{th.get('opened')}» -> resolved at «{th.get('resolved_at')}»")
    L += ["", "## The reel's words, in the order the viewer hears them"]
    for k, (w0, w1) in enumerate(plan["segments"]):
        words = display_tokens([dict(t, i=t.get("i", j)) for j, t in enumerate(toks[w0:w1 + 1], start=w0)], plan)
        L.append(f"### segment {k} ({roles[k] if k < len(roles) else '-'}) source {fmt_t(toks[w0]['s'])}-{fmt_t(toks[w1]['e'])}, tokens {w0}-{w1}")
        L.append(" ".join(fa.normalize_text(w["w"]) for w in words))
        s0 = next(s for s in sents if s["w0"] <= w0 <= s["w1"])
        before = sents[max(0, s0["i"] - 1)]
        if k > 0 or w0 != s0["w0"]:
            L.append(f"  (said just before it in the source: «{before['text']}»)")
    joins = plan.get("joins", [])
    if joins:
        L += ["", "## Joins"] + [f"- after segment {j.get('after')}: {j.get('style')} ({j.get('why', '')})" for j in joins]
    ed = plan.get("editorial", {})
    L += ["", "## Editorial notes from the author", *[f"- {k}: {ed.get(k)}" for k in ("hook", "payoff", "arc", "cuts", "reorder_why", "meaning_check", "visuals") if ed.get(k)]]
    hk = plan.get("hooks", {})
    L += ["", "## Hook options (chosen marked *)"]
    for k, o in enumerate(hk.get("options", [])):
        L.append(f"- {'*' if k == hk.get('chosen') else ' '} [{o.get('strategy')}] {o.get('line') or o.get('text', '')} :: {o.get('why', '')}")
    tt = plan.get("titles", {})
    L += ["", "## Titles (chosen marked *)"]
    for k, o in enumerate(tt.get("options", [])):
        L.append(f"- {'*' if k == tt.get('chosen') else ' '} «{o.get('text')}» {o.get('scores')}")
    sty = plan.get("style", {})
    L += ["", f"## Style: {sty.get('id')} (+ {', '.join(sty.get('mix', [])) or 'no mix'}): {sty.get('why')}", "", "## Visual beat plan"]
    by = {t["i"]: t for t in toks}
    for b in plan.get("beats", []):
        said = " ".join(by[i]["w"] for i in range(b.get("from", 0), b.get("to", -1) + 1) if i in by)
        body = {k: v for k, v in b.items() if k not in ("type", "from", "to", "purpose", "why", "id")}
        L.append(f"- {b.get('type')} [{b.get('purpose')}] on «{said[:90]}»: {body} :: {b.get('why', '')}")
    L += ["", f"## Cover: {plan.get('cover')}", "", "## Instagram caption", plan.get("caption", {}).get("text", ""),
          " ".join(plan.get("caption", {}).get("hashtags", []))]
    if warns:
        L += ["", "## Plan check warnings"] + [f"- {w}" for w in warns]
    prev = load_json(P.reel_dir(rid, "review.json"), {}).get("rounds", [])
    if prev:
        r = prev[-1]
        L += ["", f"## Previous round {r['round']}: {r['score']} ({r['decision']})"] + [f"- [{i.get('severity')}] {i.get('kind')}: {i.get('problem')} -> {i.get('fix')}" for i in r.get("issues", [])]
    p = P.reel_dir(rid, "review.packet.md")
    open(p, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"{rid}: review packet -> reels/{rid}/review.packet.md ({len(L)} lines)")
    return p


def score(scores, cfg):
    rub = cfg["quality"]["rubric"]
    return round(sum(float(scores[k]) * w for k, w in rub.items()) / sum(rub.values()) * 10, 1)


def decide(sc, gates, issues, rounds_done, cfg):
    Q = cfg["quality"]
    if not all(gates.values()):
        return "blocked"
    major = any(i.get("severity") == "major" for i in issues)
    if sc >= Q["strong"] and not major:
        return "strong"
    if rounds_done >= Q["max_rounds"]:
        return "user-decision"
    return "revise" if sc >= Q["revise"] else "rewrite"


def validate_draft(d, cfg):
    Q = cfg["quality"]
    errs, warns = [], []
    sc = d.get("scores", {})
    miss = [k for k in Q["rubric"] if not isinstance(sc.get(k), (int, float)) or not 0 <= sc[k] <= 10]
    if miss:
        errs.append(f"scores missing or outside 0-10: {miss}")
    g = d.get("gates", {})
    gm = [k for k in Q["gates"] if not isinstance(g.get(k), bool)]
    if gm:
        errs.append(f"gates must each be true / false: {gm}")
    for k in Q["gates"]:
        if g.get(k) is False and not any(i.get("gate") == k for i in d.get("issues", [])):
            errs.append(f"gate {k} is false: name the issue that fails it (issue.gate = \"{k}\")")
    for i in d.get("issues", []):
        if i.get("kind") not in Q["issue_kinds"]:
            errs.append(f"issue kind {i.get('kind')!r} not in quality.issue_kinds")
        if i.get("severity") not in ("major", "minor"):
            errs.append(f"issue {i.get('kind')}: severity major | minor")
        if not i.get("fix"):
            errs.append(f"issue {i.get('kind')}: no `fix` (a critique proposes the change)")
    if not d.get("issues") and not d.get("no_issues_reason"):
        errs.append("no issues and no no_issues_reason: the reviewer challenges the scenario, it does not rubber-stamp it")
    if not miss and min(sc.values()) >= 9:
        warns.append("every criterion >= 9: is this review challenging enough?")
    if not d.get("summary"):
        errs.append("summary is empty")
    return errs, warns


def review(P: Project, rid, override=None):
    """record the reviewer's draft as the next round (or, with override, the USER's decision to go ahead anyway)"""
    from .reels import package_hash, plan_hash
    plan = load_json(P.reel_dir(rid, "plan.json"))
    rp = P.reel_dir(rid, "review.json")
    rev = load_json(rp, {"rounds": [], "overrides": []})
    if override:
        rev.setdefault("overrides", []).append({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "video_hash": plan_hash(plan), "user_said": override})
        save_json(rp, rev)
        print(f"{rid}: user override recorded for video {plan_hash(plan)}: «{override}»")
        return rev
    dp = P.reel_dir(rid, "review.draft.json")
    d = load_json(dp, None)
    if d is None:
        raise SystemExit(f"no reels/{rid}/review.draft.json: run the reviewer (templates/briefs/critique.md) on `rf packet {P.slug} {rid}`")
    errs, warns = validate_draft(d, P.cfg)
    for w in warns:
        print("  WARN " + w)
    if errs:
        raise SystemExit(f"{rid}: review.draft.json has errors:\n  " + "\n  ".join(errs))
    sc = score(d["scores"], P.cfg)
    n = len(rev["rounds"]) + 1
    dec = decide(sc, d["gates"], d.get("issues", []), n, P.cfg)
    rnd = {**d, "round": n, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "score": sc, "decision": dec,
           "video_hash": plan_hash(plan), "package_hash": package_hash(plan)}
    rev["rounds"].append(rnd)
    save_json(rp, rev)
    os.remove(dp)
    rub = P.cfg["quality"]["rubric"]
    print(f"{rid}: review round {n}: {sc} / 100 -> {dec.upper()}")
    for k in rub:
        print(f"  {k:<10} {d['scores'][k]:>4}  x{rub[k]}")
    for k, v in d["gates"].items():
        if not v:
            print(f"  GATE FAIL {k}: {P.cfg['quality']['gates'][k]}")
    for i in d.get("issues", []):
        print(f"  [{i['severity']}] {i['kind']}: {i.get('problem', '')} -> {i['fix']}")
    nxt = {"strong": "go ahead: rf prepare", "revise": "revise plan.json on the issues, rf check, rf packet, review again",
           "rewrite": "rewrite the scenario (or drop the reel), then review again",
           "blocked": "a hard gate failed: fix it; no score overrides a gate",
           "user-decision": f"{P.cfg['quality']['max_rounds']} rounds without reaching strong: show the user and let them decide"}[dec]
    print(f"  next: {nxt}")
    return rnd


def state(P: Project, rid):
    from .reels import plan_hash
    rev = load_json(P.reel_dir(rid, "review.json"), {"rounds": []})
    plan = load_json(P.reel_dir(rid, "plan.json"))
    h = plan_hash(plan)
    last = rev["rounds"][-1] if rev.get("rounds") else None
    ov = [o for o in rev.get("overrides", []) if o["video_hash"] == h]
    if ov:
        return {"ok": True, "why": f"user override: «{ov[-1]['user_said']}»", "last": last}
    if not last:
        return {"ok": False, "why": "not reviewed yet", "last": None}
    if last["video_hash"] != h:
        return {"ok": False, "why": f"the plan changed since review round {last['round']}", "last": last}
    return {"ok": last["decision"] == "strong", "why": f"round {last['round']}: {last['score']} {last['decision']}", "last": last}


def gate(P: Project, rid):
    s = state(P, rid)
    if not s["ok"]:
        raise SystemExit(f"{rid}: the scenario is not cleared for cutting ({s['why']}). `rf packet`, the independent review, "
                         "`rf review`; only the user can override (`rf review <slug> <rid> --override \"their words\"`).")
    print(f"{rid}: review gate OK ({s['why']})")


def batch(P: Project):
    """the reels as one collection: shared topics, structures, tones, styles, cover templates, hook strategies and
    near-identical takeaways (each reel needs its own reason to exist)"""
    import difflib
    rows = []
    for rid in P.reel_ids():
        p = load_json(P.reel_dir(rid, "plan.json"))
        hk = p.get("hooks", {})
        ch = (hk.get("options") or [{}])[hk.get("chosen", 0)] if hk.get("options") else {}
        rows.append({"rid": rid, "structure": p.get("story", {}).get("structure"), "tone": p.get("story", {}).get("tone"),
                     "style": p.get("style", {}).get("id"), "cover": p.get("cover", {}).get("template"),
                     "hook": ch.get("strategy"), "takeaway": p.get("story", {}).get("takeaway", ""),
                     "beats": "+".join(sorted({b.get("type") for b in p.get("beats", [])}))})
    out = {"reels": rows, "shares": {}, "warnings": []}
    n = len(rows)
    for k in ("structure", "tone", "style", "cover", "hook"):
        cnt = {}
        for r in rows:
            cnt[r[k] or "-"] = cnt.get(r[k] or "-", 0) + 1
        out["shares"][k] = cnt
        top = max(cnt.items(), key=lambda x: x[1]) if cnt else ("-", 0)
        if n >= 4 and top[1] / n > 0.5 and top[0] != "-":
            out["warnings"].append(f"{top[1]} of {n} reels share {k} {top[0]!r}: is that what each reel's content asks for?")
    for i in range(n):
        for j in range(i + 1, n):
            a, b = rows[i]["takeaway"], rows[j]["takeaway"]
            if a and b and difflib.SequenceMatcher(None, a, b).ratio() > 0.6:
                out["warnings"].append(f"{rows[i]['rid']} and {rows[j]['rid']} have near-identical takeaways: keep the stronger one")
    save_json(P.path("analysis/batch.json"), out)
    for r in rows:
        print(f"  {r['rid']:<12} {str(r['structure']):<40} {str(r['tone']):<12} {str(r['style']):<13} {str(r['cover']):<9} {r['hook']}")
    for k, v in out["shares"].items():
        print(f"  {k}: {v}")
    for w in out["warnings"]:
        print("  WARN " + w)
    print("-> analysis/batch.json")
    return out
