"""Karaoke caption markup, the caption layout judge, the review rules, covers."""
import re

import pytest

from rf import persian as fa
from rf import quality, subcheck
from rf.common import config


def test_karaoke_markup_wraps_whole_words_only():
    toks = ["از", "Visual", "Studio", "می‌خوایم", "API‌ها"]
    h = fa.tokens_html(toks, word_ids=[f"w{k}" for k in range(len(toks))])
    for k in range(len(toks)):
        assert f'id="w{k}"' in h and f'id="w{k}f"' in h
    # a Persian word is never split across spans (its letters keep their joined forms)
    assert re.search(r'<span class="w" id="w3">می‌خوایم<span class="f"', h)
    # the two English tokens share one LTR island, each its own word span
    isl = re.findall(r'<bdi dir="ltr" class="lt">(.*?)</bdi>(?= )', h)
    assert isl and 'id="w1"' in isl[0] and 'id="w2"' in isl[0]
    assert 'class="w ltr" id="w1"' in h


def test_karaoke_markup_overlay_is_the_same_text():
    h = fa.tokens_html(["سلام"], word_ids=["a"])
    base, over = re.findall(r">([^<>]+)<", h)[:2]
    assert base == over == "سلام"


def W(text, box, island=-1, f=None):
    return {"text": text, "box": box, "island": island, "f": f or box}


SAFE = {"left": 60, "right": 960, "top": 200, "bottom": 1500}


def test_judge_accepts_rtl_with_an_ltr_island():
    cap = {"id": "c0", "box": [90, 1200, 930, 1300], "moved": 0, "words": [
        W("از", [800, 1200, 860, 1260]), W("Visual", [500, 1200, 640, 1260], 0), W("Studio", [650, 1200, 790, 1260], 0),
        W("استفاده", [300, 1200, 480, 1260])]}
    assert subcheck.judge(cap, SAFE) == []


def test_judge_flags_wrong_order_shift_and_three_lines():
    cap = {"id": "c1", "box": [90, 1200, 930, 1500], "moved": 1, "words": [
        W("یک", [300, 1200, 360, 1260]), W("دو", [800, 1200, 860, 1260], f=[790, 1200, 850, 1260]),
        W("سه", [800, 1290, 860, 1350]), W("چهار", [800, 1380, 860, 1440])]}
    errs = " ".join(subcheck.judge(cap, SAFE))
    assert "right-to-left" in errs and "off its word" in errs and "3 lines" in errs and "moved" in errs


def test_judge_flags_english_island_reversed():
    cap = {"id": "c2", "box": [90, 1200, 930, 1300], "moved": 0, "words": [
        W("Visual", [650, 1200, 790, 1260], 0), W("Studio", [500, 1200, 640, 1260], 0)]}
    assert any("left to right" in e for e in subcheck.judge(cap, SAFE))


def test_timing_flags_backwards_words():
    caps = [{"id": "c0", "a": 0.0, "b": 2.0, "words": [{"w": "a", "s": 0.5, "e": 0.8}, {"w": "b", "s": 0.3, "e": 0.6}]}]
    assert subcheck.timing(caps)


def good_draft(cfg, **kw):
    d = {"scores": {k: 9 for k in cfg["quality"]["rubric"]}, "gates": {k: True for k in cfg["quality"]["gates"]},
         "issues": [{"kind": "weak-hook", "severity": "minor", "problem": "p", "fix": "f"}], "summary": "s"}
    d.update(kw)
    return d


def test_review_rules():
    cfg = config()
    d = good_draft(cfg)
    assert quality.validate_draft(d, cfg)[0] == []
    sc = quality.score(d["scores"], cfg)
    assert sc == 90.0
    assert quality.decide(sc, d["gates"], d["issues"], 1, cfg) == "strong"
    # a hard gate beats any score
    g = dict(d["gates"], meaning_preserved=False)
    assert quality.decide(99, g, d["issues"], 1, cfg) == "blocked"
    # a major issue keeps a high score from passing; rounds are bounded
    major = [{"kind": "weak-conclusion", "severity": "major", "fix": "x"}]
    assert quality.decide(90, d["gates"], major, 1, cfg) == "revise"
    assert quality.decide(80, d["gates"], [], cfg["quality"]["max_rounds"], cfg) == "user-decision"
    assert quality.decide(60, d["gates"], [], 1, cfg) == "rewrite"


def test_review_draft_must_challenge_and_explain_gates():
    cfg = config()
    errs, _ = quality.validate_draft(good_draft(cfg, issues=[]), cfg)
    assert any("rubber-stamp" in e for e in errs)
    errs, _ = quality.validate_draft(good_draft(cfg, gates=dict(good_draft(cfg)["gates"], sync_ok=False)), cfg)
    assert any("sync_ok" in e for e in errs)


def _ghost():
    from rf.common import ghost
    try:
        ghost()
        return True
    except SystemExit:
        return False


needs_ghost = pytest.mark.skipif(not _ghost(), reason="needs a Ghost Editor install (config ghost_editor or GHOST_EDITOR)")


@needs_ghost
def test_cover_templates_build_and_mark_the_accent_word():
    from rf import covers
    for t in covers.TEMPLATES:
        if t == "photo":
            continue
        v = {"icon": "brain", "a": "کد زدن", "b": "ساختن", "strike": "AI کار رو کم می‌کنه", "number": "۶ ماه",
             "nodes": ["مسئله", "AI", "راه‌حل"], "lines": ["$ git commit"], "word": "Flow"}
        h, fit = covers.build_html({"template": t, "title": "چرا *Flow* رو گم کردیم؟", "kicker": "k", "visual": v})
        assert '<span class="em">' in h and 'dir="rtl"' in h and fit[0] >= 100
    with pytest.raises(SystemExit):
        covers.icon("nope")


def _chrome():
    from rf.deliver import chrome_path
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False
    return chrome_path() is not None


@needs_ghost
@pytest.mark.skipif(not _chrome(), reason="needs Playwright + Chrome")
def test_mixed_persian_english_captions_render_in_order_without_shift():
    """real lines from a Persian talk: English islands, a line that opens in English, Persian comma, digits, ZWNJ"""
    from rf.cli import MIXED
    errs, res = subcheck.check_lines(MIXED)
    assert errs == []
    assert len(res["caps"]) == len(MIXED)
    assert all(c["moved"] == 0 for c in res["caps"])


@needs_ghost
@pytest.mark.skipif(not _chrome(), reason="needs Playwright + Chrome")
def test_caption_judge_catches_a_split_island_in_a_real_render():
    """two separate LTR islands swap places in an RTL line: the rendered order check must see it"""
    import rf.persian as fa_
    orig = fa_.tokens_html

    def split_islands(tokens, emph=None, cls="lt", em_cls="em", word_ids=None):
        return " ".join(f'<bdi dir="ltr"><span class="w ltr" id="{word_ids[k]}">{t}<span class="f" id="{word_ids[k]}f"><span>{t}</span></span></span></bdi>'
                        if fa_.has_latin(t) else f'<span class="w" id="{word_ids[k]}">{t}<span class="f" id="{word_ids[k]}f"><span>{t}</span></span></span>'
                        for k, t in enumerate(tokens))
    fa_.tokens_html = split_islands
    try:
        errs, _ = subcheck.check_lines([["از", "Visual", "Studio", "استفاده"]])
    finally:
        fa_.tokens_html = orig
    assert any("right-to-left" in e or "left to right" in e for e in errs)
