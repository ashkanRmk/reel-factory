"""Reel scaffolding and the plan check: selection -> reels/<NN>-<cid>/plan.json + words.md (the token-indexed words
Opus plans against), and a strict check of a filled plan before anything is cut."""
from __future__ import annotations

import hashlib
import json
import os
import re

from . import persian as fa
from .common import Project, fmt_t, load_json, save_json
from .select import kept, runs
from .transcribe import load_sentences, load_tokens

BEAT_KEYS = {"hook": {"text"}, "term": {"term"}, "list": {"items"}, "number": {"value"}, "statement": {"text"},
             "broll": {"src", "source", "license"}, "counter": {"value"}, "compare": {"a", "b"}, "diagram": {"nodes"},
             "chart": {"bars", "source"}, "code": {"lines"}, "ui": {"lines"}, "kinetic": set(), "quote": set()}


def _split_timed(w, text):
    """a fix that says several words for one timed token: each word gets a share of the token's time in proportion to
    its length (marked est=True). Whisper gave one start / end for the whole run, so this is the best evidence there is;
    the caption QA counts these words."""
    parts = text.split()
    if len(parts) <= 1:
        return [dict(w, w=text)]
    total = sum(len(p) for p in parts)
    out, t = [], w["s"]
    for k, p in enumerate(parts):
        d = (w["e"] - w["s"]) * len(p) / total
        out.append(dict(w, w=p, s=round(t, 3), e=round(t + d if k + 1 < len(parts) else w["e"], 3), est=True, sub=k))
        t += d
    return out


def parse_fixes(plan):
    """captions.fixes: {"<i>": "text"} respells one token; {"<a>-<b>": "text"} replaces the run of tokens a..b (a Whisper
    split or merge: "کو برنتیز" -> "Kubernetes"); "" drops the text (its time goes to the token before)"""
    single, ranges = {}, {}
    for k, v in plan.get("captions", {}).get("fixes", {}).items():
        k = str(k).strip()
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", k)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if b < a:
                raise SystemExit(f"captions.fixes {k!r}: the range runs backwards")
            ranges[a] = (b, v)
        else:
            single[int(k)] = v
    return single, ranges


def display_tokens(words, plan):
    """the reel's tokens as they are shown and subtitled (edit order). captions.fixes respell a token Whisper misheard
    (to what was SAID, never a paraphrase), replace a run of tokens with the words actually said (re-aligned: the run's
    first start to its last end, split by length when it is several words), or drop a token's text."""
    single, ranges = parse_fixes(plan)
    out, k = [], 0
    while k < len(words):
        w = words[k]
        if w["i"] in ranges:
            b, text = ranges[w["i"]]
            j = k
            while j + 1 < len(words) and words[j]["i"] < b and words[j + 1]["i"] == words[j]["i"] + 1:
                j += 1
            if words[j]["i"] != b:
                raise SystemExit(f"captions.fixes {w['i']}-{b}: those tokens are not one continuous run in this reel's cut")
            run = dict(w, e=words[j]["e"], raw=" ".join(x.get("raw", x["w"]) for x in words[k:j + 1]), merged=[w["i"], b])
            k = j + 1
            if text == "":
                if out:
                    out[-1] = dict(out[-1], e=run["e"])
                continue
            out += _split_timed(run, text)
            continue
        k += 1
        if w["i"] in single:
            if single[w["i"]] == "":
                if out:
                    out[-1] = dict(out[-1], e=w["e"])
                continue
            out += _split_timed(w, single[w["i"]])
            continue
        out.append(w)
    return out


VIDEO_KEYS = ("segments", "joins", "framing", "captions", "beats", "style")
PACKAGE_KEYS = ("cover", "caption", "titles")


def _h(plan, keys):
    keep = {k: plan.get(k) for k in keys}
    return hashlib.sha1(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def plan_hash(plan):
    """what the video is made of: a change here needs a new preview and a new approval"""
    return _h(plan, VIDEO_KEYS)


def legacy_hash(plan):
    """the plan hash approvals stored before the video / package split (segments, framing, captions, beats, cover,
    caption): an approval recorded then stays valid while that plan is unchanged"""
    return _h(plan, ("segments", "framing", "captions", "beats", "cover", "caption"))


def approval_current(a, plan):
    """does an approval record still pin this plan's video?"""
    if not a:
        return False
    if a.get("package_hash") is None and "at" in a:          # recorded before the split
        return a.get("plan_hash") in (plan_hash(plan), legacy_hash(plan))
    return a.get("plan_hash") == plan_hash(plan)


def package_hash(plan):
    """the packaging (cover, title, caption): a change here is re-packaged without re-rendering the video"""
    return _h(plan, PACKAGE_KEYS)


def sentence_lines(toks, sents, w0, w1, mark=""):
    lines = []
    for s in sents:
        if s["w1"] < w0 or s["w0"] > w1:
            continue
        ws = " ".join(f"{t['i']}:{t['w']}" for t in toks[max(w0, s["w0"]):min(w1, s["w1"]) + 1])
        lines.append(f"{mark}S{s['i']} {fmt_t(s['s'])} | {ws}")
    return lines


def words_md(P: Project, rid, segs, toks, sents, roles=None, context=2):
    """the token-indexed words of every segment, in narrative order, with `context` sentences on each side marked `~`
    (they are NOT in the reel: they are there to check that a segment does not lean on something outside it)"""
    lines = [f"# {rid}: the words of this reel", "",
             "Each line is one sentence: `S<index> mm:ss | <token>:<word> ...`. Plan segments, beats, emphasis and framing",
             "with these token indices (global: the same index in every reel of this video). Segments are in NARRATIVE",
             "order. Lines starting with `~` are the context around a segment, not in the reel. `rf words <slug> S<a>-S<b>`",
             "prints any other part of the video; `rf search <slug> <words>` finds a statement anywhere in it.", ""]
    for k, (w0, w1) in enumerate(segs):
        role = (roles or [None] * len(segs))[k] if roles and k < len(roles) else None
        s0 = next(s for s in sents if s["w0"] <= w0 <= s["w1"])
        s1 = next(s for s in sents if s["w0"] <= w1 <= s["w1"])
        lines.append(f"## segment {k}{' (' + role + ')' if role else ''}: tokens {w0}-{w1}, S{s0['i']}-S{s1['i']} at {fmt_t(s0['s'])}")
        for s in sents[max(0, s0["i"] - context):s0["i"]]:
            lines += sentence_lines(toks, sents, s["w0"], s["w1"], "~")
        lines += sentence_lines(toks, sents, w0, w1)
        for s in sents[s1["i"] + 1:s1["i"] + 1 + context]:
            lines += sentence_lines(toks, sents, s["w0"], s["w1"], "~")
        lines.append("")
    open(P.reel_dir(rid, "words.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")


def scaffold(rid, c, order, segs, roles):
    return {"id": rid, "candidate": c["id"], "order": order, "status": "draft", "title": c.get("title", ""),
            "story": {"structure": c.get("structure", ""), "purpose": c.get("rationale", ""), "audience": c.get("audience", ""),
                      "tone": c.get("tone", ""), "takeaway": c.get("takeaway", ""), "promise": "", "delivers": "",
                      "threads": []},
            "segments": segs, "roles": roles, "joins": [],
            "hooks": {"options": c.get("hook_options", []), "chosen": c.get("hook_chosen", 0)},
            "titles": {"options": [], "chosen": 0},
            "style": {"id": "", "why": "", "mix": []},
            "framing": {"tight": []}, "captions": {"fixes": {}, "emphasis": [], "breaks": [], "hide": [], "karaoke": True},
            "beats": [], "cover": {"template": "", "title": "", "kicker": "", "visual": {}},
            "caption": {"text": "", "hashtags": []},
            "editorial": {"hook": c.get("hook", ""), "payoff": c.get("payoff", ""), "rationale": c.get("rationale", ""),
                          "arc": "", "cuts": "", "meaning_check": "", "visuals": "", "reorder_why": c.get("reorder_why", "")}}


def init_reels(P: Project, only=None):
    from .select import segments as cand_segments
    sel = load_json(P.path("analysis/selection.json"))
    if sel.get("status") != "approved" and not only:
        raise SystemExit("analysis/selection.json is not approved yet: approve it in the dashboard (or `rf approve selection`)")
    cands = {c["id"]: c for c in load_json(P.path("analysis/candidates.scored.json"))["candidates"]}
    sents, toks = load_sentences(P), load_tokens(P)
    made = []
    for s in sel["selected"]:
        if only and s["id"] not in only:
            continue
        c = cands[s["id"]]
        rid = f"r{s['order']:02d}-{c['id']}"
        os.makedirs(P.reel_dir(rid), exist_ok=True)
        segs, roles = [], []
        for sg in cand_segments(c):
            drop = set(sg.get("drop", []))
            a, b = sg["sentences"]
            for x, y in runs([i for i in range(a, b + 1) if i not in drop]):
                segs.append([sents[x]["w0"], sents[y]["w1"]])
                roles.append(sg.get("role", "story"))
        if not os.path.exists(P.reel_dir(rid, "plan.json")):
            save_json(P.reel_dir(rid, "plan.json"), scaffold(rid, c, s["order"], segs, roles))
        else:
            plan = load_json(P.reel_dir(rid, "plan.json"))
            segs, roles = plan["segments"], plan.get("roles")
        words_md(P, rid, segs, toks, sents, roles)
        made.append(rid)
        print(f"  {rid}: {len(segs)} segment(s) -> reels/{rid}/plan.json, words.md")
    return made


def print_words(P: Project, spec, context=0):
    """`rf words`: token-indexed sentences for S<a>-S<b> ranges anywhere in the video (cheap: no full transcript load in
    the conversation, only the part needed)"""
    sents, toks = load_sentences(P), load_tokens(P)
    for part in spec:
        m = re.fullmatch(r"S?(\d+)(?:-S?(\d+))?", part.strip())
        if not m:
            raise SystemExit(f"bad range {part!r}: S<a>-S<b>")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        a, b = max(0, a - context), min(len(sents) - 1, b + context)
        for s in sents[a:b + 1]:
            print("\n".join(sentence_lines(toks, sents, s["w0"], s["w1"])))
        print()


def search(P: Project, words, limit=40):
    """`rf search`: sentences anywhere in the video containing all the given words (Persian characters normalised)"""
    sents = load_sentences(P)
    want = [fa.normalize_chars(w).replace("‌", "") for w in words]
    hits = 0
    for s in sents:
        t = fa.normalize_chars(s["text"]).replace("‌", "")
        if all(w in t for w in want):
            print(f"S{s['i']:<4} {fmt_t(s['s'])}  {s['text']}")
            hits += 1
            if hits >= limit:
                print(f"... (first {limit})")
                break
    if not hits:
        print("no sentence contains all of: " + " ".join(words))


def _tok_time(toks, i, end=False):
    return toks[i]["e" if end else "s"]


def reel_duration(P, plan, toks):
    from .cut import piece_bounds
    cc = P.cfg["cut"]
    return sum(b - a for a, b, *_ in piece_bounds(toks, plan["segments"], P.meta["fps"], cc["pre_roll"], cc["post_roll"], cc.get("max_pause")))


def edit_start(P, plan, toks):
    """token index -> its start in edit seconds (approximate: pieces as cut, without silence trimming)"""
    from .cut import piece_bounds
    cc = P.cfg["cut"]
    out, acc = {}, 0.0
    for a, b, w0, w1 in piece_bounds(toks, plan["segments"], P.meta["fps"], cc["pre_roll"], cc["post_roll"], cc.get("max_pause")):
        for i in range(w0, w1 + 1):
            out[i] = acc + toks[i]["s"] - a
        acc += b - a
    return out


def check_plan(P: Project, rid, quiet=False):
    """errors stop the cut; warnings are for Opus (and the reviewer) to read"""
    from .builder import PURPOSES, SEC, styles
    from .covers import TEMPLATES
    plan = load_json(P.reel_dir(rid, "plan.json"))
    toks, sents = load_tokens(P), load_sentences(P)
    cfg = P.cfg
    N = cfg["narrative"]
    errs, warns = [], []
    segs = plan.get("segments", [])
    inside = set()
    starts = {s["w0"] for s in sents}
    ends = {s["w1"] for s in sents}
    for w0, w1 in segs:
        if not (0 <= w0 <= w1 < len(toks)):
            errs.append(f"segment {[w0, w1]} out of range")
            continue
        r = set(range(w0, w1 + 1))
        if r & inside:
            errs.append(f"segment {[w0, w1]} overlaps another segment (a token is used once)")
        inside |= r
        if w0 not in starts:
            warns.append(f"segment {[w0, w1]} starts inside a sentence (token {w0}: {toks[w0]['w']}): check the meaning survives")
        if w1 not in ends:
            warns.append(f"segment {[w0, w1]} ends inside a sentence (token {w1}: {toks[w1]['w']})")
    roles = plan.get("roles") or []
    if roles and len(roles) != len(segs):
        errs.append(f"roles has {len(roles)} entries for {len(segs)} segments")
    reordered = any(segs[k][0] < segs[k - 1][0] for k in range(1, len(segs)))
    noncontig = [k for k in range(1, len(segs)) if segs[k][0] != segs[k - 1][1] + 1]
    ed = plan.get("editorial", {})
    if reordered and not (ed.get("reorder_why") or "").strip():
        errs.append("segments are reordered: editorial.reorder_why must say why the new order keeps the speaker's meaning")
    if (reordered or noncontig) and len((ed.get("meaning_check") or "").strip()) < 20:
        errs.append("a multi-segment reel needs editorial.meaning_check: what each join keeps and why the speaker's position is unchanged")
    from .select import DEPENDENT_OPENERS
    for k in noncontig:
        w = fa.strip_punct(toks[segs[k][0]]["w"]) if segs and segs[k][0] < len(toks) else ""
        if w in DEPENDENT_OPENERS:
            warns.append(f"segment {k} opens on «{w}», which may point back at something outside the reel (check words.md ~context)")
    joins = {j.get("after"): j for j in plan.get("joins", [])}
    for j in plan.get("joins", []):
        if j.get("style") not in ("punch", "flash", "cut", "cover"):
            errs.append(f"join after segment {j.get('after')}: style must be punch | flash | cut | cover")
    dur = 0
    if not errs and segs:
        dur = reel_duration(P, plan, toks)
        d = cfg["selection"]["duration"]
        if not (d["hard_min"] <= dur <= d["hard_max"]):
            errs.append(f"about {dur:.0f} s: outside {d['hard_min']}-{d['hard_max']} s")
        elif not (d["min"] <= dur <= d["max"]):
            warns.append(f"about {dur:.0f} s: outside the {d['min']}-{d['max']} s target")
    first = segs[0][0] if segs else 0
    t_ed = edit_start(P, plan, toks) if segs and not errs else {}

    def need(i, what):
        if i not in inside:
            errs.append(f"{what}: token {i} is not inside the reel's segments")

    # ---- story, hook, titles: the editorial contract the reviewer scores
    st = plan.get("story", {})
    if st.get("structure") and st["structure"] not in N["structures"]:
        errs.append(f"story.structure {st['structure']!r} is not one of config narrative.structures")
    for f in ("structure", "purpose", "audience", "takeaway", "promise", "delivers"):
        if not (st.get(f) or "").strip():
            errs.append(f"story.{f} is empty (what does the viewer gain? what does the hook promise and where is it delivered?)")
    for th in st.get("threads", []):
        if not th.get("resolved_at"):
            errs.append(f"story thread «{th.get('opened', '?')}» has no resolved_at: every thread the reel opens is closed by the end")
    hk = plan.get("hooks", {})
    opts = hk.get("options", [])
    if len(opts) < N["hook_options_min"]:
        errs.append(f"hooks.options has {len(opts)} option(s): at least {N['hook_options_min']} different strategies before choosing")
    elif not (0 <= hk.get("chosen", -1) < len(opts)):
        errs.append("hooks.chosen does not index an option")
    else:
        strategies = {o.get("strategy") for o in opts}
        if len(strategies) < min(3, len(opts)):
            warns.append("hook options repeat the same strategy: explore different ones")
        ch = opts[hk["chosen"]]
        if ch.get("tokens"):
            if ch["tokens"][0] != first:
                errs.append(f"the chosen hook starts at token {ch['tokens'][0]} but the reel starts at {first}: segment 0 opens on the hook")
        if t_ed:
            late = [i for i in range(first, segs[0][1] + 1) if t_ed.get(i, 99) > N["hook_max_seconds"]]
            if not late:
                warns.append("the whole first segment is inside the hook window: fine for a one-line hook")
    tt = plan.get("titles", {})
    topts = tt.get("options", [])
    if len(topts) < N["titles_min"]:
        errs.append(f"titles.options has {len(topts)} title(s): write at least {N['titles_min']} before choosing")
    for k, o in enumerate(topts):
        sc = o.get("scores", {})
        miss = [c for c in N["title_criteria"] if not isinstance(sc.get(c), (int, float))]
        if miss:
            errs.append(f"titles.options[{k}] «{o.get('text', '')}»: missing scores {miss}")
        if re.search(r"[يك]", o.get("text", "")):
            errs.append(f"titles.options[{k}]: Arabic ي/ك")
    if topts and 0 <= tt.get("chosen", -1) < len(topts):
        ch = topts[tt["chosen"]]
        if ch.get("scores", {}).get("accuracy", 10) < 8:
            errs.append(f"the chosen title «{ch['text']}» scores accuracy {ch['scores']['accuracy']} < 8: a title never promises what the reel does not say")
        best = max(topts, key=lambda o: sum(o.get("scores", {}).values()))
        if best is not ch and sum(best.get("scores", {}).values()) - sum(ch.get("scores", {}).values()) > 6:
            warns.append(f"the chosen title scores well below «{best['text']}»: say why in titles.why")
        if len(ch.get("text", "")) > N["title_max_chars"]:
            warns.append(f"the chosen title is {len(ch['text'])} characters (> {N['title_max_chars']}): it must read at thumbnail size")
        w0 = (ch.get("text", "").split() or [""])[0]
        if w0 in N["weak_title_openers"] and "؟" not in ch.get("text", ""):
            warns.append(f"the chosen title opens on «{w0}», a topic label: does it create curiosity or only describe?")
    elif topts:
        errs.append("titles.chosen does not index an option")
    # ---- style
    sty = plan.get("style", {})
    packs = styles()
    if not sty.get("id"):
        errs.append("style.id is empty: choose a style pack for THIS reel's content (rf capabilities)")
    elif sty["id"] not in packs:
        errs.append(f"style.id {sty['id']!r} is not a pack ({', '.join(sorted(packs))})")
    if not (sty.get("why") or "").strip():
        errs.append("style.why is empty: say what in the content makes this the right treatment")
    used = {sty.get("id")} | {b.get("style") for b in plan.get("beats", []) if b.get("style")}
    used.discard(None)
    used.discard("")
    if len(used) > 2:
        errs.append(f"{len(used)} style packs in one reel: a base and at most one mix-in")
    # ---- beats
    beats = plan.get("beats", [])
    for k, b in enumerate(beats):
        t = b.get("type")
        if t not in SEC:
            errs.append(f"beat {k}: unknown type {t!r} ({', '.join(sorted(SEC))})")
            continue
        miss = [x for x in BEAT_KEYS.get(t, ()) if not b.get(x)]
        if miss:
            errs.append(f"beat {k} ({t}): missing {miss}")
        if b.get("purpose") not in PURPOSES:
            errs.append(f"beat {k} ({t}): purpose must be one of {sorted(PURPOSES)} (every visual change earns its place)")
        if not (b.get("why") or "").strip():
            warns.append(f"beat {k} ({t}): no `why`")
        if b.get("style") and b["style"] not in packs:
            errs.append(f"beat {k}: style {b['style']!r} is not a pack")
        for f in ("from", "to"):
            need(b.get(f, -1), f"beat {k} ({t}) {f}")
        for it in b.get("items", []) + b.get("nodes", []) + b.get("bars", []):
            if it.get("at") is not None:
                need(it["at"], f"beat {k} item")
        for side in ("a", "b"):
            if isinstance(b.get(side), dict) and b[side].get("at") is not None:
                need(b[side]["at"], f"beat {k} {side}")
        if t == "chart" and not b.get("source"):
            errs.append(f"beat {k} (chart): `source` is required (\"spoken\" or the citation of the data)")
        if t == "hook" and b.get("from") in t_ed and t_ed[b["from"]] > N["hook_max_seconds"]:
            warns.append(f"beat {k}: the hook lands after the first {N['hook_max_seconds']:.0f} s")
        if t == "broll":
            lic = b.get("license", "")
            if lic and not any(lic.lower().startswith(x.lower()) for x in cfg["assets"]["licenses_ok"]):
                errs.append(f"beat {k} (broll): license {lic!r} is not on the allowed list (config assets.licenses_ok)")
        for f in ("text", "gloss", "title", "label", "kicker"):
            if isinstance(b.get(f), str) and re.search(r"[يك]", b[f]):
                errs.append(f"beat {k} {f}: Arabic ي/ك (use Persian ی/ک)")
    for k in range(1, len(beats)):
        pass
    # monotony: the same component three times running, or no visual change for a long stretch
    kinds = [b.get("type") for b in sorted(beats, key=lambda b: t_ed.get(b.get("from"), 0))]
    for k in range(2, len(kinds)):
        if kinds[k] == kinds[k - 1] == kinds[k - 2]:
            warns.append(f"three {kinds[k]} beats in a row: visual monotony")
            break
    if t_ed and dur:
        marks = sorted({0.0, dur} | {t_ed.get(b.get("from"), 0) for b in beats} |
                       {t_ed.get(x[0], 0) for x in plan.get("framing", {}).get("tight", []) if x[0] in t_ed} |
                       {t_ed.get(segs[k][0], 0) for k in noncontig})
        gaps = [(b - a, a) for a, b in zip(marks, marks[1:])]
        long = [(g, a) for g, a in gaps if g > 14]
        if long:
            g, a = max(long)
            warns.append(f"{g:.0f} s with no visual change from {a:.0f} s: is the speech carrying it, or is a pattern interrupt missing?")
    # ---- captions
    for f in ("emphasis", "breaks"):
        for i in plan.get("captions", {}).get(f, []):
            need(i, f"captions.{f}")
    try:
        single, ranges = parse_fixes(plan)
    except SystemExit as e:
        errs.append(str(e))
        single, ranges = {}, {}
    for i, v in single.items():
        need(i, "captions.fixes")
        if re.search(r"[يك]", v):
            errs.append(f"captions.fixes {i}: Arabic ي/ك")
    for a_, (b_, v) in ranges.items():
        need(a_, "captions.fixes range")
        need(b_, "captions.fixes range")
        if re.search(r"[يك]", v):
            errs.append(f"captions.fixes {a_}-{b_}: Arabic ي/ك")
    if plan.get("captions", {}).get("mode") not in (None, "color", "fill"):
        errs.append("captions.mode must be color or fill (or absent: the style pack decides)")
    for w0, w1 in plan.get("framing", {}).get("tight", []):
        need(w0, "framing.tight")
        need(w1, "framing.tight")
    for j in plan.get("joins", []):
        if not (isinstance(j.get("after"), int) and 0 <= j["after"] < len(segs) - 1):
            errs.append(f"join {j}: `after` must be a segment index 0..{len(segs) - 2}")
    for k in noncontig:
        if (k - 1) not in joins:
            warns.append(f"join after segment {k - 1} has no style: it gets the default ({cfg['cut'].get('join_default', 'punch')})")
    # ---- packaging
    cv = plan.get("cover", {})
    ct = cv.get("title", "")
    if not ct:
        errs.append("cover.title is empty")
    elif len(ct) > 48:
        warns.append(f"cover.title is {len(ct)} characters: aim for <= 34")
    if cv.get("template") and cv["template"] not in TEMPLATES:
        errs.append(f"cover.template {cv['template']!r} is not one of {', '.join(TEMPLATES)}")
    if not cv.get("template"):
        errs.append("cover.template is empty: choose the composition that carries THIS idea (rf capabilities)")
    vis = cv.get("visual") or {}
    if vis.get("image") and not (vis.get("source") and vis.get("license")):
        errs.append("cover.visual.image needs source and license")
    cap = plan.get("caption", {})
    if not cap.get("text"):
        errs.append("caption.text is empty")
    elif len(cap["text"]) + sum(len(h) + 1 for h in cap.get("hashtags", [])) > 2200:
        errs.append("caption over Instagram's 2200 characters")
    else:
        low = cap["text"].lower()
        cta = [x for x in N["generic_cta"] if x.lower() in low]
        if cta:
            warns.append(f"caption has a generic call to action ({', '.join(cta)}): keep it only if it adds something")
        emo = len(re.findall(r"[\U0001F300-\U0001FAFF☀-➿]", cap["text"]))
        if emo > 2:
            warns.append(f"caption has {emo} emojis: the voice is an engineer's, not an ad's")
        first_line = cap["text"].strip().split("\n")[0]
        if ct and fa.normalize_text(first_line).strip("؟?!. ") == fa.normalize_text(ct).strip("؟?!. "):
            warns.append("the caption's first line repeats the cover title: add something the video does not say on screen")
    if len(cap.get("hashtags", [])) > 5:
        errs.append("more than 5 hashtags (Instagram's limit)")
    for h in cap.get("hashtags", []):
        if not re.fullmatch(r"#[\w‌]+", h):
            errs.append(f"hashtag {h!r}: one word, starting with #")
    for f in ("hook", "payoff", "rationale", "meaning_check", "visuals"):
        if not ed.get(f):
            warns.append(f"editorial.{f} is empty")
    if not quiet:
        for w in warns:
            print("  WARN " + w)
    if errs:
        raise SystemExit(f"{rid}: plan.json has errors:\n  " + "\n  ".join(errs))
    if not quiet:
        print(f"{rid}: plan OK ({len(segs)} segment(s){', reordered' if reordered else ''}, {len(noncontig)} join(s), "
              f"{len(beats)} beat(s), style {sty.get('id')}, ~{dur:.0f} s, video {plan_hash(plan)} / package {package_hash(plan)})")
    return plan, warns


TEXT_FIELDS = ("text", "gloss", "title", "label", "kicker", "value", "display", "prompt", "vs")


def normalize_plan_text(P: Project, rid):
    """Persian display form for every text field Opus wrote (ی/ک, ZWNJ, ، ؟, Persian digits outside Latin tokens)"""
    p = P.reel_dir(rid, "plan.json")
    plan = load_json(p)

    def norm_obj(o):
        for f in TEXT_FIELDS:
            if isinstance(o.get(f), str) and f != "value" or (f == "value" and isinstance(o.get(f), str)):
                o[f] = fa.normalize_text(o[f])
        for f in ("items", "nodes", "bars"):
            for it in o.get(f, []) or []:
                if isinstance(it, dict):
                    norm_obj(it)
                    if isinstance(it.get("items"), list):
                        it["items"] = [fa.normalize_text(x) if isinstance(x, str) else x for x in it["items"]]
        for side in ("a", "b"):
            if isinstance(o.get(side), dict):
                norm_obj(o[side])
                o[side]["items"] = [fa.normalize_text(x) for x in o[side].get("items", [])]
        if isinstance(o.get("lines"), list) and o.get("type") == "ui":
            o["lines"] = [fa.normalize_text(x) for x in o["lines"]]
    for b in plan.get("beats", []):
        norm_obj(b)
    for f in ("title", "kicker", "foot"):
        if plan.get("cover", {}).get(f):
            plan["cover"][f] = fa.normalize_text(plan["cover"][f])
    for o in plan.get("titles", {}).get("options", []):
        if o.get("text"):
            o["text"] = fa.normalize_text(o["text"])
    if plan.get("caption", {}).get("text"):
        plan["caption"]["text"] = "\n".join(fa.normalize_text(x) for x in plan["caption"]["text"].split("\n"))
    plan.setdefault("caption", {})["hashtags"] = [fa.normalize_chars(h).replace(" ", "_") for h in plan.get("caption", {}).get("hashtags", [])]
    save_json(p, plan)
