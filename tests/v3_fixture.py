"""A small synthetic Persian project for the V3 tests: no media, a real transcript shape (60 sentences of 10 words,
0.4 s a word), the ingest / transcribe stages recorded as done, the source artifacts written."""
from __future__ import annotations

import json
import os

from rf.common import Project, save_json

WORDS = "ما با هوش مصنوعی کد می‌نویسیم ولی هنوز معماری را خودمان طراحی می‌کنیم".split()


def make(tmp, slug="t", mode="supervised"):
    d = os.path.join(str(tmp), slug)
    os.makedirs(os.path.join(d, "transcript"))
    os.makedirs(os.path.join(d, "cache"))
    os.makedirs(os.path.join(d, "analysis"))
    toks, sents, t = [], [], 0.5
    for si in range(60):
        w0 = len(toks)
        for k in range(10):
            toks.append({"i": len(toks), "w": WORDS[(si + k) % len(WORDS)], "s": round(t, 2), "e": round(t + 0.35, 2), "p": 0.9})
            t += 0.4
        sents.append({"i": si, "w0": w0, "w1": len(toks) - 1, "s": toks[w0]["s"], "e": toks[-1]["e"], "pause_before": 0.3,
                      "text": " ".join(x["w"] for x in toks[w0:]), "low_conf": 0.0})
        t += 0.3
    save_json(os.path.join(d, "transcript", "tokens.json"), {"meta": {}, "tokens": toks})
    save_json(os.path.join(d, "transcript", "sentences.json"), sents)
    open(os.path.join(d, "transcript", "digest.md"), "w").write("\n".join(f"S{s['i']} {s['text']}" for s in sents))
    for f in ("cache/audio48k.wav", "cache/audio16k.wav", "analysis/face_src.json"):
        open(os.path.join(d, f), "w").write("x")
    save_json(os.path.join(d, "project.json"), {"slug": slug, "source": "/nonexistent/talk.mp4", "source_sig": "abc123", "fps": 25,
                                                "mode": mode, "probe": {"duration": t, "width": 3840, "height": 2160, "fps": 25.0}})
    P = Project(d)
    from rf.core import commands as C, pipeline as PL, state as S
    S.record_done(P, "ingest", PL.ingest_fp(P), ["cache/audio48k.wav", "cache/audio16k.wav", "analysis/face_src.json"])
    S.record_done(P, "transcribe", PL.transcribe_fp(P), ["transcript/tokens.json", "transcript/sentences.json", "transcript/digest.md"])
    C.source_artifacts(P)
    return P


def scenario(cid, a, b, topic=None):
    """a two-segment, reordered scenario over sentences a..b (about 40 s)"""
    m = (a + b) // 2
    return {"id": cid, "title": f"سناریو {cid}", "topic": topic or f"topic-{cid}", "structure": "problem>insight>solution",
            "tone": "calm", "audience": "مهندس نرم‌افزار", "objective": "یک دیدگاه تازه",
            "segments": [{"sentences": [m + 1, b], "role": "hook"}, {"sentences": [a, m], "role": "payoff"}],
            "reorder_why": "the verdict moves to the front; the same verdict closes his argument",
            "hook_options": [{"strategy": s, "sentences": [m + 1, m + 1], "line": "خط", "why": "w"} for s in ("bold-claim", "curiosity-gap", "contradiction")],
            "hook_chosen": 0, "takeaway": "معماری هنوز کار ماست", "payoff": "the reframe", "rationale": "private", "risks": "private-risk",
            "scores": {k: 9 for k in ("hook", "narrative", "retention", "payoff", "value", "curiosity", "visual", "title", "cover", "share")}}


def content_plan(n=3):
    return {"video_summary": "یک گفتگو درباره‌ی هوش مصنوعی", "candidates": [scenario(f"c0{i + 1}", i * 12, i * 12 + 9) for i in range(n)]}


def review(plan, decisions):
    return {"reviews": [{"candidate": c["id"], "decision": decisions.get(c["id"], "approve"),
                         "scores": {k: 9 for k in ("hook", "narrative", "retention", "payoff", "value", "curiosity", "visual", "title", "cover", "share")},
                         "evidence": [{"claim": "hook is his verdict", "sentences": c["segments"][0]["sentences"]}],
                         "weaknesses": [] if decisions.get(c["id"], "approve") == "approve" else ["the hook is slow"],
                         "revisions": [] if decisions.get(c["id"], "approve") != "revise" else [{"what": "hook", "how": "open on S5"}]}
                        for c in plan["candidates"]],
            "batch": {"diversity": "fine", "summary": "ok"}}


def visual_plan(rp):
    w0 = rp["segments"][0][0]
    return {"style": {"id": "swiss-grid", "mix": [], "why": "a strong opinion"},
            "beats": [{"type": "hook", "from": w0, "to": w0 + 3, "text": "خط", "purpose": "attention", "why": "w"}],
            "joins": [{"after": 0, "style": "punch", "why": "jump"}], "framing": {"tight": []},
            "captions": {"karaoke": True, "emphasis": [w0 + 1], "breaks": [], "hide": []}, "editorial_visuals": "type-led",
            "direction": {"rationale": "r", "identity": "i", "rhythm": "r", "subtitles": "s", "sound": "s", "transitions": "t", "fallbacks": []}}


def publishing_plan(title="عنوان", template="poster"):
    return {"titles": {"options": [{"text": f"{title} {i}", "scores": {"accuracy": 9}} for i in range(8)], "chosen": 0, "why": "w"},
            "cover": {"template": template, "title": title, "kicker": "", "visual": {}},
            "caption": {"text": "یک خط\nیک سوال؟", "hashtags": ["#ai"]}, "rationale": "r"}


def write(tmp, name, d):
    p = os.path.join(str(tmp), name)
    json.dump(d, open(p, "w"), ensure_ascii=False)
    return p
