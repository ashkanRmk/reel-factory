"""Ownership of a reel's decisions, and the deterministic merge into the engine's render input.

Three agents own three artifacts; the render engine (rf/cut.py, rf/builder.py, rf/deliver.py ...) keeps reading ONE
`reels/<rid>/plan.json`, which is now derived:

  reel-plan        (content strategist)   story, segments, roles, hooks, narrative editorial, captions.fixes
  visual-plan      (creative director)    style, beats, joins, framing, captions styling, editorial.visuals, direction
  publishing-plan  (publishing designer)  titles, cover, caption

`compose()` merges the current versions into plan.json (validated by the existing plan check), `split()` is its
inverse (migration of pre-V3 plans). A pre-V3 plan that does not fit the contracts is kept as
`reels/<rid>/legacy-plan.json` and serves as the base the artifacts overlay.
"""
from __future__ import annotations

import os

from ..common import fmt_t, load_json, save_json
from . import artifacts as A

NARRATIVE_EDITORIAL = ("hook", "payoff", "rationale", "arc", "cuts", "reorder_why", "meaning_check")
VISUAL_CAPTION_KEYS = ("karaoke", "emphasis", "breaks", "hide", "mode")


def mapping(P, segs, roles):
    """source segment mapping: exact source times of every segment, computed (never typed by a model)"""
    from ..transcribe import load_tokens
    toks = load_tokens(P)
    out = []
    for k, (w0, w1) in enumerate(segs):
        if not (0 <= w0 <= w1 < len(toks)):
            continue
        s, e = toks[w0]["s"], toks[w1]["e"]
        words = " ".join(t["w"] for t in toks[w0:w1 + 1])
        out.append({"segment": k, "tokens": [w0, w1], "start": round(s, 3), "end": round(e, 3), "start_tc": fmt_t(s),
                    "end_tc": fmt_t(e), "role": roles[k] if k < len(roles) else "", "quote": words[:400]})
    return out


def split(plan):
    """plan.json -> (reel-plan, visual-plan, publishing-plan) data"""
    ed, cap = plan.get("editorial", {}) or {}, plan.get("captions", {}) or {}
    rp = {"id": plan.get("id"), "candidate": plan.get("candidate"), "order": plan.get("order", 0), "status": plan.get("status", "final"),
          "title": plan.get("title", ""), "story": plan.get("story"), "segments": plan.get("segments"), "roles": plan.get("roles") or [],
          "hooks": plan.get("hooks"), "editorial": {k: ed[k] for k in NARRATIVE_EDITORIAL if k in ed},
          "captions_fixes": cap.get("fixes", {}), "mapping": []}
    vp = {"style": plan.get("style"), "beats": plan.get("beats", []), "joins": plan.get("joins", []), "framing": plan.get("framing", {}),
          "captions": {k: cap[k] for k in VISUAL_CAPTION_KEYS if k in cap}, "editorial_visuals": ed.get("visuals", ""),
          "direction": plan.get("direction")}
    pp = {"titles": plan.get("titles"), "cover": plan.get("cover"), "caption": plan.get("caption"), "rationale": plan.get("packaging_rationale")}
    return rp, vp, pp


def merge(base, rp, vp, pp, versions=None):
    plan = dict(base or {})
    if rp:
        for k in ("id", "candidate", "order", "status", "title", "story", "segments", "roles", "hooks"):
            if k in rp:
                plan[k] = rp[k]
        plan["editorial"] = {**(plan.get("editorial") or {}), **rp.get("editorial", {})}
        plan["captions"] = {**(plan.get("captions") or {}), "fixes": rp.get("captions_fixes", {})}
    if vp:
        for k in ("style", "beats", "joins", "framing"):
            if k in vp:
                plan[k] = vp[k]
        plan["captions"] = {**(plan.get("captions") or {}), **vp.get("captions", {})}
        plan.setdefault("editorial", {})["visuals"] = vp.get("editorial_visuals", plan.get("editorial", {}).get("visuals", ""))
    if pp:
        for k in ("titles", "cover", "caption"):
            if k in pp:
                plan[k] = pp[k]
    if versions:
        plan["_v3"] = versions
    return plan


def default_joins(P, plan):
    """a join for every jump the creative director did not treat (config cut.join_default), so a plan never cuts blind"""
    segs = plan.get("segments", [])
    have = {j.get("after") for j in plan.get("joins", [])}
    add = []
    for k in range(1, len(segs)):
        if segs[k][0] != segs[k - 1][1] + 1 and (k - 1) not in have:
            add.append({"after": k - 1, "style": P.cfg["cut"].get("join_default", "punch"), "why": "default: a jump in the source (compose)"})
    if add:
        plan["joins"] = sorted(plan.get("joins", []) + add, key=lambda j: j["after"])
    return add


def compose(P, rid, write=True):
    """merge the current reel-plan / visual-plan / publishing-plan into reels/<rid>/plan.json; returns (plan, changed)"""
    rp, vp, pp = (A.data(P, k, rid) for k in ("reel-plan", "visual-plan", "publishing-plan"))
    base = load_json(P.reel_dir(rid, "legacy-plan.json"), {})
    vers = {k: A.head_version(P, k, rid) for k in ("reel-plan", "visual-plan", "publishing-plan")}
    plan = merge(base, rp, vp, pp, vers)
    default_joins(P, plan)
    cur = load_json(P.reel_dir(rid, "plan.json"), None)
    changed = cur != plan
    if write and changed:
        save_json(P.reel_dir(rid, "plan.json"), plan)
    return plan, changed
