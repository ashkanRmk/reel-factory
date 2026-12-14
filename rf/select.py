"""Stage 3-4: check Opus's content opportunities (analysis/candidates.json) against the transcript, score them with the
creative rubric (config quality.rubric, 0-100), and propose a selection of non-redundant, diverse reels. Weak ideas are
never promoted to fill a quota: the quota is a ceiling.

analysis/candidates.json (written by Opus after reading the WHOLE digest; templates/briefs/select-content.md):
{"video_summary": "...", "themes": [...], "opportunities": [...optional map of ideas...],
 "candidates": [{"id": "c01", "title": "<working title>", "topic": "kebab-tag", "structure": "<pattern id>",
                 "tone": "provocative|reflective|...", "audience": "who it is for", "takeaway": "what the viewer gains",
                 "segments": [{"sentences": [240, 243], "role": "hook", "why": "..."},
                              {"sentences": [40, 47], "role": "context", "drop": [44]}, ...],   # NARRATIVE order
                 "hook_options": [{"strategy": "...", "sentences": [240, 240], "line": "...", "why": "..."}, x3+],
                 "hook_chosen": 0,
                 "scores": {"hook": 0-10, "narrative": .., "retention": .., "payoff": .., "value": .., "curiosity": ..,
                            "visual": .., "title": .., "cover": .., "share": ..},
                 "rationale": "...", "risks": "..."}]}
The legacy form {"sentences": [a, b], "drop": [...]} with the six old axes is still read.
"""
from __future__ import annotations

from .common import Project, fmt_t, load_json, save_json
from .transcribe import load_sentences, load_tokens

LEGACY_AXES = ("hook", "coherence", "educational", "emotional", "retention", "shareability")
# a segment that opens on one of these words leans on something said before it
DEPENDENT_OPENERS = {"این", "اون", "آن", "همین", "همون", "پس", "بنابراین", "درنتیجه", "اونجا", "اینجا", "دومی", "سومی",
                     "که", "ولی", "اما", "چون", "یعنی", "بعدش", "همینطور", "خب", "حالا", "this", "that", "so", "but"}


def segments(c):
    """a candidate's segments in narrative order: [{"sentences": [a, b], "role", "drop"}]"""
    if c.get("segments"):
        return c["segments"]
    return [{"sentences": c["sentences"], "role": "story", "drop": c.get("drop", [])}]


def kept(c):
    """every sentence the candidate uses (narrative order)"""
    out = []
    for s in segments(c):
        a, b = s["sentences"]
        drop = set(s.get("drop", []))
        out += [i for i in range(a, b + 1) if i not in drop]
    return out


def runs(idx):
    """sentence indices -> runs [[a, b]] of consecutive ones, in the given (narrative) order"""
    out = []
    for i in idx:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def token_segments(c, sents):
    return [[sents[a]["w0"], sents[b]["w1"]] for a, b in runs(kept(c))]


def duration(c, sents, cut, toks=None, fps=25):
    """the reel's length after the cut: kept sentences, pre / post roll, long pauses trimmed (cut.py's own math)"""
    if toks is None:
        return sum((sents[b]["e"] + cut["post_roll"]) - (sents[a]["s"] - cut["pre_roll"]) for a, b in runs(kept(c)))
    from .cut import piece_bounds
    return sum(b - a for a, b, *_ in piece_bounds(toks, token_segments(c, sents), fps, cut["pre_roll"], cut["post_roll"], cut.get("max_pause")))


def weighted(scores, weights):
    return round(sum(float(scores.get(k, 0)) * w for k, w in weights.items()) / sum(weights.values()), 2)


def rubric_score(scores, cfg):
    """0-100 from the creative rubric (quality.rubric weights, 0-10 per criterion); legacy six-axis scores map to the
    old weights x 10 so old projects still sort"""
    rub = cfg["quality"]["rubric"]
    if all(k in scores for k in rub):
        return round(10 * weighted(scores, rub), 1)
    return round(10 * weighted(scores, cfg["selection"]["weights"]), 1)


def verdict(score, cfg):
    q = cfg["quality"]
    return "strong" if score >= q["strong"] else "revise" if score >= q["revise"] else "rewrite"


def is_chronological(c):
    starts = [s["sentences"][0] for s in segments(c)]
    return starts == sorted(starts)


def validate(P: Project):
    cfg, sel, Q = P.cfg, P.cfg["selection"], P.cfg["quality"]
    sents, toks = load_sentences(P), load_tokens(P)
    data = load_json(P.path("analysis/candidates.json"))
    cands, errs, warns = data.get("candidates", []), [], []
    n = len(cands)
    if not (sel["candidates_min"] <= n <= sel["candidates_max"]):
        warns.append(f"{n} candidates (the brief asks for {sel['candidates_min']}-{sel['candidates_max']}; fewer is fine only "
                     "when the video has fewer standalone moments: say so in video_summary)")
    structures = set(cfg["narrative"]["structures"])
    ids = set()
    for c in cands:
        cid = c.get("id")
        if not cid or cid in ids:
            errs.append(f"candidate without a unique id: {c.get('title')}")
            continue
        ids.add(cid)
        legacy = not c.get("segments")
        bad = False
        used = set()
        for k, s in enumerate(segments(c)):
            a, b = s.get("sentences", [None, None])
            if not (isinstance(a, int) and isinstance(b, int) and 0 <= a <= b < len(sents)):
                errs.append(f"{cid}: segment {k} sentences {s.get('sentences')} out of range 0..{len(sents) - 1}")
                bad = True
                continue
            if any(not (a < d < b) for d in s.get("drop", [])):
                errs.append(f"{cid}: segment {k} drop must name sentences strictly inside {a}..{b} (never the first or the last)")
            r = set(range(a, b + 1))
            if r & used:
                errs.append(f"{cid}: segment {k} reuses sentences of another segment")
            used |= r
            first = sents[a]["text"].split()[0] if sents[a]["text"].split() else ""
            if k > 0 and first.strip("،,.") in DEPENDENT_OPENERS:
                warns.append(f"{cid}: segment {k} (S{a}) opens on «{first}», which may point at something said outside the reel")
        if bad:
            continue
        sc = c.get("scores", {})
        need = LEGACY_AXES if legacy and not all(k in sc for k in Q["rubric"]) else tuple(Q["rubric"])
        miss = [k for k in need if not isinstance(sc.get(k), (int, float))]
        if miss:
            errs.append(f"{cid}: missing scores {miss}")
            continue
        if not legacy:
            if c.get("structure") not in structures:
                errs.append(f"{cid}: structure {c.get('structure')!r} is not one of config narrative.structures")
            if len(c.get("hook_options", [])) < cfg["narrative"]["hook_options_min"]:
                errs.append(f"{cid}: {len(c.get('hook_options', []))} hook option(s); at least {cfg['narrative']['hook_options_min']}")
            if not (c.get("takeaway") or "").strip():
                errs.append(f"{cid}: no takeaway (what does the viewer gain by watching this reel?)")
            roles = [s.get("role") for s in segments(c)]
            if roles and roles[-1] not in ("payoff", "close", "question", "story"):
                warns.append(f"{cid}: the last segment's role is {roles[-1]!r}: a reel ends on its payoff or a deliberate question")
            if not is_chronological(c) and not c.get("reorder_why"):
                warns.append(f"{cid}: segments are reordered: say in reorder_why why the new order keeps the speaker's meaning")
        c["duration"] = round(duration(c, sents, cfg["cut"], toks, P.meta["fps"]), 1)
        c["score"] = rubric_score(sc, cfg)
        c["verdict"] = verdict(c["score"], cfg)
        c["start"] = sents[segments(c)[0]["sentences"][0]]["s"]
        c["end"] = sents[segments(c)[-1]["sentences"][1]]["e"]
        c["chronological"] = is_chronological(c)
        c["n_segments"] = len(runs(kept(c)))
        d = sel["duration"]
        if not (d["hard_min"] <= c["duration"] <= d["hard_max"]):
            warns.append(f"{cid}: {c['duration']} s is outside {d['hard_min']}-{d['hard_max']} s: it will not be selected")
        elif not (d["min"] <= c["duration"] <= d["max"]):
            warns.append(f"{cid}: {c['duration']} s is outside the {d['min']}-{d['max']} s target")
    data["candidates"] = cands
    save_json(P.path("analysis/candidates.scored.json"), data)
    for c in sorted([c for c in cands if "score" in c], key=lambda c: -c["score"]):
        segs = "chron" if c["chronological"] else "REORD"
        print(f"  {c['id']:<5} {c['score']:5.1f} {c['verdict']:<7} {c['duration']:5.1f}s {c['n_segments']}seg {segs} "
              f"{c.get('structure', '-'):<34} {c.get('topic', '-'):<18} {c.get('title', '')}")
    for w in warns:
        print("  WARN " + w)
    if errs:
        raise SystemExit("candidates.json has errors:\n  " + "\n  ".join(errs))
    print(f"{len(cands)} candidates scored -> analysis/candidates.scored.json")
    return data


def overlap(c1, c2):
    k1, k2 = set(kept(c1)), set(kept(c2))
    return len(k1 & k2) / max(1, min(len(k1), len(k2)))


def axis_gate(c, cfg):
    gates = cfg["selection"]["min_axis"]
    return [k for k, v in gates.items() if k in c["scores"] and c["scores"][k] < v]


def propose(P: Project, max_reels=None, min_score=None, exclude=None):
    """greedy by rubric score: a candidate is taken when it clears every gate and is not redundant with one already
    taken (sentence overlap above max_overlap, or the same topic). Diversity (structure, tone) is soft: a candidate held
    back only for diversity goes to a reserve that fills empty slots at the end, because diversity is never forced when
    the source does not support it."""
    cfg = P.cfg
    sel = cfg["selection"]
    max_reels = max_reels or sel["max_reels"]
    min_score = sel["min_score_100"] if min_score is None else min_score
    div = sel.get("diversity", {})
    data = validate(P)
    d = sel["duration"]
    taken, rejected, reserve = [], [], []

    def redundant(c):
        for t in taken:
            if overlap(c, t) > sel["max_overlap"]:
                return f"overlaps {t['id']} ({overlap(c, t):.0%} of its sentences)"
            if c.get("topic") and c.get("topic") == t.get("topic"):
                return f"same topic as {t['id']} ({c['topic']}), which scored higher"
        return None

    for c in sorted(data["candidates"], key=lambda c: -c["score"]):
        why = (exclude or {}).get(c["id"])
        if why:
            pass
        elif c["score"] < min_score:
            why = f"score {c['score']} < {min_score}"
        elif axis_gate(c, cfg):
            why = "below the minimum on " + ", ".join(axis_gate(c, cfg))
        elif not (d["hard_min"] <= c["duration"] <= d["hard_max"]):
            why = f"{c['duration']} s outside {d['hard_min']}-{d['hard_max']} s"
        else:
            why = redundant(c)
        if why is None and len(taken) >= max_reels:
            why = f"quota of {max_reels} reached"
        if why is None:
            for key, cap in (("structure", div.get("max_same_structure")), ("tone", div.get("max_same_tone"))):
                if cap and c.get(key) and sum(1 for t in taken if t.get(key) == c[key]) >= cap:
                    reserve.append((c, f"diversity: {cap} reels already use {key} {c[key]!r}"))
                    why = "reserve"
                    break
        if why == "reserve":
            continue
        (rejected.append({"id": c["id"], "score": c["score"], "reason": why}) if why else taken.append(c))
    for c, why in reserve:              # diversity is a preference: an empty slot is filled by the best held-back reel
        if len(taken) < max_reels and redundant(c) is None:
            c["_note"] = "taken from the diversity reserve (nothing more varied cleared the bar)"
            taken.append(c)
        else:
            rejected.append({"id": c["id"], "score": c["score"], "reason": why})
    taken.sort(key=lambda c: c["start"])
    out = {"status": "proposed", "max_reels": max_reels, "min_score": min_score,
           "selected": [{"id": c["id"], "order": i + 1, "score": c["score"], "verdict": c["verdict"], "duration": c["duration"],
                         "title": c.get("title"), "topic": c.get("topic"), "structure": c.get("structure"), "tone": c.get("tone"),
                         "segments": c.get("n_segments"), "chronological": c.get("chronological"),
                         "rationale": c.get("rationale", ""), "note": c.get("_note", "")} for i, c in enumerate(taken)],
           "rejected": rejected, "diversity": diversity_report(taken)}
    save_json(P.path("analysis/selection.json"), out)
    print(f"\nproposed {len(taken)} reel(s) of max {max_reels} (min score {min_score}):")
    for s in out["selected"]:
        print(f"  {s['order']:>2}. {s['id']:<5} {s['score']:5.1f} {s['verdict']:<7} {s['duration']:5.1f}s {s.get('structure') or '-':<34} {s['title']}")
    if len(taken) < max_reels:
        print(f"  ({max_reels - len(taken)} slot(s) left empty on purpose: nothing else clears the bar)")
    for k, v in out["diversity"].items():
        print(f"  diversity {k}: {v}")
    print("-> analysis/selection.json (status: proposed). Opus reviews it; the user approves it in the dashboard.")
    return out


def diversity_report(items, keys=("topic", "structure", "tone")):
    """how many reels share each value (a batch of ten tellings of one argument shows up here)"""
    out = {}
    for k in keys:
        cnt = {}
        for c in items:
            v = c.get(k) or "-"
            cnt[v] = cnt.get(v, 0) + 1
        out[k] = dict(sorted(cnt.items(), key=lambda x: -x[1]))
    return out
