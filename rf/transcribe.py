"""Stage 2: transcribe the WHOLE source once with MLX Whisper Large V3 (Persian, word timestamps), cached by the audio,
the model and the prompt; then the timed tokens (Persian characters, ZWNJ, channel term fixes), the sentences, the
digest Opus reads, and a full-length SRT.

The decode settings are Ghost Editor's anti-merge settings (scripts/transcribe.py ANTI_MERGE: no conditioning on the
previous text, temperature fallback, hallucination_silence_threshold): on long recordings they also stop the
repetition loops Whisper falls into after a long pause.
"""
from __future__ import annotations

import os
import re
import sys
import time

from . import persian as fa
from .common import PY, ROOT, Project, file_sig, fmt_t, ghost, load_json, save_json, sig

ANTI_MERGE_FALLBACK = dict(condition_on_previous_text=False, temperature=(0.0, 0.2, 0.4), no_speech_threshold=0.6,
                           compression_ratio_threshold=2.2, hallucination_silence_threshold=1.0)


def anti_merge(cfg):
    try:
        sys.path.insert(0, os.path.join(ghost(cfg), "scripts"))
        from transcribe import ANTI_MERGE  # Ghost Editor's decode settings
        return dict(ANTI_MERGE)
    except Exception:
        return dict(ANTI_MERGE_FALLBACK)
    finally:
        sys.path.pop(0)


def prompt(cfg):
    t = cfg["transcribe"]
    p = t["initial_prompt"]
    gl = os.path.join(ROOT, t.get("glossary", ""))
    if os.path.isfile(gl):
        terms = [x.strip() for x in open(gl, encoding="utf-8") if x.strip() and not x.startswith("#")]
        extra = "، ".join(terms[:40])
        p = f"{p} {extra}."
    return p[:900]


def whisper_words(raw):
    """a Whisper result (segments[].words[word/start/end/probability]) or the my-editor format (w/s/e/p) -> tokens"""
    toks = []
    for si, seg in enumerate(raw.get("segments", [])):
        for w in seg.get("words", []):
            text = str(w.get("word", w.get("w", ""))).strip()
            s, e = w.get("start", w.get("s")), w.get("end", w.get("e"))
            if not text or s is None or e is None:
                continue
            toks.append({"w": text, "s": round(float(s), 3), "e": round(float(e), 3),
                         "p": round(float(w.get("probability", w.get("p", 1.0))), 3), "seg": si})
    return toks


def run_whisper(P: Project, force=False, import_from=None):
    cfg = P.cfg
    t = cfg["transcribe"]
    audio = P.path("cache/audio16k.wav")
    if not os.path.exists(audio):
        raise SystemExit("no cache/audio16k.wav: run `rf ingest` first")
    pr = prompt(cfg)
    key = sig("whisper", P.meta["source_sig"], t["model"], t["language"], pr)
    dst = P.path("transcript/whisper.json")
    if os.path.exists(dst) and not force:
        have = load_json(dst).get("meta", {})
        if have.get("cache_key") == key or have.get("imported_from"):
            print(f"transcript: cached ({have.get('model')}, {have.get('imported_from') or 'this source'})")
            return load_json(dst)
    if import_from:
        raw = load_json(import_from)
        m = raw.get("meta", {})
        if m.get("model") and "large-v3" not in m["model"] and not force:
            raise SystemExit(f"{import_from} was made with {m['model']}, not Whisper Large V3 (--force to import anyway)")
        if raw.get("segments") and raw["segments"][-1].get("end", 0) < P.meta["probe"]["duration"] * 0.8 and not force:
            raise SystemExit(f"{import_from} stops at {raw['segments'][-1]['end']:.0f} s of {P.meta['probe']['duration']:.0f} s: "
                             "not a transcript of the whole source (--force to import anyway)")
        raw["meta"] = {**m, "imported_from": os.path.abspath(import_from), "imported": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "model": m.get("model", "unknown"), "cache_key": key if m.get("model") == t["model"] else None}
        save_json(dst, raw)
        print(f"transcript: imported {import_from} ({m.get('model')})")
        return raw
    try:
        import mlx_whisper
    except ImportError:
        raise SystemExit(f"mlx_whisper is not in {PY}: run `uv pip install mlx-whisper` in {ROOT}/.venv")
    try:
        import mlx.core as mx
        mx.random.seed(0)
    except Exception:
        pass
    print(f"transcribing {P.meta['probe']['duration'] / 60:.1f} min with {t['model']} ({t['language']}) - one pass, cached afterwards")
    t0 = time.time()
    res = mlx_whisper.transcribe(audio, path_or_hf_repo=t["model"], language=t["language"], word_timestamps=True,
                                 initial_prompt=pr, verbose=False, **anti_merge(cfg))
    res["meta"] = {"cache_key": key, "model": t["model"], "language": t["language"], "initial_prompt": pr,
                   "elapsed_sec": round(time.time() - t0, 1), "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save_json(dst, res)
    print(f"transcript: {len(res.get('segments', []))} segments in {time.time() - t0:.0f} s -> {dst}")
    return res


def speech_mask(wav16, hop=0.05):
    """per 50 ms window: is there voice-level energy? (relative to this recording's own speech level)"""
    import wave

    import numpy as np
    w = wave.open(wav16, "rb")
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    n = int(16000 * hop)
    x = x[: len(x) // n * n].reshape(-1, n)
    db = 10 * np.log10(np.mean(x * x, axis=1) + 1e-10)
    level = np.percentile(db, 70)
    return db > level - 18, x.reshape(-1)


def find_gaps(toks, mask, hop=0.05, min_gap=1.2, stretched=1.6, min_voiced=1.0):
    """spans with speech energy but no words: a silence between two words that is not silent, or one word Whisper
    stretched over seconds of speech. -> [(a, b, index of the token before or None)]"""
    spans = []
    for k in range(len(toks) - 1):
        a, b = toks[k]["e"], toks[k + 1]["s"]
        if toks[k]["e"] - toks[k]["s"] > stretched:
            a = toks[k]["s"] + 0.6
        if b - a >= min_gap:
            m = mask[int(a / hop):int(b / hop)]
            if m.sum() * hop >= min_voiced and m.mean() > 0.35:
                spans.append((round(a, 2), round(b, 2), k))
    return spans


def repair(P: Project, toks, cfg, force=False):
    """re-transcribe ONLY the spans Whisper skipped (same model, the words before as the prompt) and splice them in;
    cached in transcript/repairs.json, so the full transcription still happens once"""
    dst = P.path("transcript/repairs.json")
    mask, audio = speech_mask(P.path("cache/audio16k.wav"))
    gaps = find_gaps(toks, mask)
    key = sig("repair", [(a, b) for a, b, _ in gaps], cfg["transcribe"]["model"])
    have = load_json(dst, {})
    if not force and have.get("key") == key:
        rep = have["spans"]
    else:
        rep = []
        if gaps:
            try:
                import mlx_whisper
            except ImportError:
                print(f"  {len(gaps)} untranscribed speech span(s) found but mlx_whisper is missing: not repaired")
                return toks, []
            t = cfg["transcribe"]
            print(f"  re-transcribing {len(gaps)} span(s) of speech Whisper skipped ({sum(b - a for a, b, _ in gaps):.0f} s)")
            for a, b, k in gaps:
                x0, x1 = max(0.0, a - 0.3), b + 0.3
                ctx = " ".join(w["w"] for w in toks[max(0, k - 30):k + 1])
                r = mlx_whisper.transcribe(audio[int(x0 * 16000):int(x1 * 16000)], path_or_hf_repo=t["model"], language=t["language"],
                                           word_timestamps=True, initial_prompt=ctx, condition_on_previous_text=False,
                                           temperature=(0.0, 0.2, 0.4), no_speech_threshold=0.6, compression_ratio_threshold=2.2)
                words = [{"w": w["word"].strip(), "s": round(x0 + w["start"], 3), "e": round(x0 + w["end"], 3),
                          "p": round(float(w.get("probability", 1.0)), 3), "seg": toks[k]["seg"], "repaired": True}
                         for sg in r.get("segments", []) for w in sg.get("words", []) if w["word"].strip()]
                words = [w for w in words if w["s"] >= a - 0.05 and w["e"] <= b + 0.35]
                rep.append({"a": a, "b": b, "after": k, "words": words})
        save_json(dst, {"key": key, "spans": rep})
    if not rep:
        return toks, rep
    out = list(toks)
    for r in sorted(rep, key=lambda r: -r["after"]):
        k, ws = r["after"], r["words"]
        if not ws:
            continue
        if out[k]["e"] > ws[0]["s"]:
            out[k] = dict(out[k], e=round(max(out[k]["s"] + 0.1, ws[0]["s"] - 0.02), 3))
        out[k + 1:k + 1] = ws
    n = sum(len(r["words"]) for r in rep)
    print(f"  repaired {sum(1 for r in rep if r['words'])} span(s): +{n} words")
    return out, rep


def build_tokens(raw, cfg, P=None, force=False):
    toks = whisper_words(raw)
    if P is not None:
        toks, _ = repair(P, toks, cfg, force)
    for t in toks:
        t["raw"] = t["w"]
        t["w"] = fa.fix_zwnj(fa.normalize_chars(t["w"]))
    toks = fa.join_split_affixes(toks)
    terms = os.path.join(ROOT, cfg["transcribe"]["terms"])
    if os.path.exists(terms):
        toks = fa.apply_terms(toks, fa.load_terms(terms))
    # monotonic times (Whisper occasionally gives a word that starts before the previous one ends)
    for i in range(1, len(toks)):
        if toks[i]["s"] < toks[i - 1]["s"]:
            toks[i]["s"] = toks[i - 1]["s"]
        toks[i]["e"] = max(toks[i]["e"], toks[i]["s"] + 0.02)
    for i, t in enumerate(toks):
        t["i"] = i
    return toks


END = re.compile(r"[.!?؟…]$")


def sentences(toks, cfg):
    a = cfg["analysis"]
    out, cur = [], []
    for k, t in enumerate(toks):
        cur.append(t)
        nxt = toks[k + 1] if k + 1 < len(toks) else None
        gap = (nxt["s"] - t["e"]) if nxt else 99
        seg_end = nxt is not None and nxt["seg"] != t["seg"]
        if nxt is None or gap > a["sentence_gap"] or END.search(t["w"]) or (seg_end and (gap > 0.25 or len(cur) >= 12)):
            out.append(cur)
            cur = []
    # split very long sentences at their largest internal pause
    final = []
    stack = out[::-1]
    while stack:
        c = stack.pop()
        if len(c) <= a["sentence_max_words"]:
            final.append(c)
            continue
        lo, hi = len(c) // 4, len(c) - len(c) // 4
        k = max(range(lo, hi), key=lambda j: c[j + 1]["s"] - c[j]["e"])
        stack += [c[k + 1:], c[:k + 1]]
    res = []
    for i, c in enumerate(final):
        prev_end = final[i - 1][-1]["e"] if i else 0.0
        res.append({"i": i, "w0": c[0]["i"], "w1": c[-1]["i"], "s": c[0]["s"], "e": c[-1]["e"],
                    "pause_before": round(c[0]["s"] - prev_end, 2), "text": " ".join(t["w"] for t in c),
                    "low_conf": round(sum(1 for t in c if t.get("p", 1) < 0.4) / len(c), 2)})
    return res


def digest(P: Project, sents):
    """transcript/digest.md: every sentence with its index and source time, paragraphs at long pauses. Opus reads the
    whole of it before proposing a single candidate."""
    pg = P.cfg["analysis"]["paragraph_gap"]
    m = P.meta
    lines = [f"# Transcript digest: {m['slug']}", "",
             f"Source: {os.path.basename(m['source'])}, {m['probe']['duration'] / 60:.1f} min, {len(sents)} sentences.",
             "Format: `[S<index> mm:ss.s-mm:ss.s] text`. A `?` after the index marks a sentence with many low-confidence words.",
             "Candidates and reels reference sentences by index (S<index>) and words by token index (tokens.json).", ""]
    for s in sents:
        if s["i"] and s["pause_before"] >= pg:
            lines.append("")
        q = "?" if s["low_conf"] > 0.3 else ""
        lines.append(f"[S{s['i']}{q} {fmt_t(s['s'])}-{fmt_t(s['e'])}] {s['text']}")
    open(P.path("transcript/digest.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")


def srt_time(t):
    ms = int(round(max(0.0, t) * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(path, cues):
    """cues [(start, end, text)] -> an SRT file; Persian lines are wrapped in RLM so players keep them right to left"""
    with open(path, "w", encoding="utf-8") as f:
        for n, (a, b, text) in enumerate(cues, 1):
            lines = [fa.srt_line(x) for x in text.split("\n")]
            f.write(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n" + "\n".join(lines) + "\n\n")


def transcribe(P: Project, force=False, import_from=None):
    raw = run_whisper(P, force, import_from)
    toks = build_tokens(raw, P.cfg, P, force)
    sents = sentences(toks, P.cfg)
    save_json(P.path("transcript/tokens.json"), {"meta": raw.get("meta", {}), "tokens": toks})
    save_json(P.path("transcript/sentences.json"), sents)
    digest(P, sents)
    write_srt(P.path("transcript/source.srt"), [(s["s"], s["e"], fa.normalize_text(s["text"])) for s in sents])
    words = len(toks)
    low = sum(1 for t in toks if t.get("p", 1) < 0.4)
    print(f"tokens {words} ({low} low-confidence), sentences {len(sents)} -> transcript/digest.md, tokens.json, sentences.json, source.srt")


def load_tokens(P: Project):
    return load_json(P.path("transcript/tokens.json"))["tokens"]


def load_sentences(P: Project):
    return load_json(P.path("transcript/sentences.json"))
