import shutil
import subprocess

import pytest

from rf import cut, deliver, reels, select


def toks_from(times):
    return [{"i": k, "w": f"w{k}", "s": s, "e": e} for k, (s, e) in enumerate(times)]


TOKS = toks_from([(0.0, 0.4), (0.5, 0.9), (1.0, 1.4), (3.0, 3.4), (3.5, 3.9), (10.0, 10.4), (10.5, 10.9)])


def test_split_pauses_only_at_long_silences():
    assert cut.split_pauses(TOKS, [[0, 4]], 0.8) == [[0, 2], [3, 4]]
    assert cut.split_pauses(TOKS, [[0, 4]], None) == [[0, 4]]


def test_piece_bounds_cut_in_the_middle_of_the_silence_and_snap_to_frames():
    p = cut.piece_bounds(TOKS, [[0, 2], [5, 6]], 25, 0.12, 0.28)
    assert len(p) == 2
    (a0, b0, w0, w1), (a1, b1, *_) = p
    assert a0 == 0.0 and (w0, w1) == (0, 2)
    assert b0 == pytest.approx(1.68)                 # 1.4 + .28, under the 2.2 midpoint
    assert a1 == pytest.approx(9.88)                 # 10.0 - .12
    for x in (a0, b0, a1, b1):
        assert abs(x * 25 - round(x * 25)) < 1e-6


def test_piece_bounds_keep_narrative_order():
    """a reel may open on a later line and go back: pieces follow the plan's order, not the source's"""
    p = cut.piece_bounds(TOKS, [[5, 6], [0, 2]], 25, 0.12, 0.28)
    assert [(x[2], x[3]) for x in p] == [(5, 6), (0, 2)]
    assert p[0][0] > p[1][1]


def test_piece_bounds_refuse_overlapping_segments():
    with pytest.raises(SystemExit):
        cut.piece_bounds(TOKS, [[3, 6], [0, 4]], 25, 0.12, 0.28)


def test_adjacent_reordered_pieces_never_share_source_time():
    p = cut.piece_bounds(TOKS, [[3, 4], [0, 2]], 25, 0.12, 0.28)
    (a0, b0, *_), (a1, b1, *_) = p
    assert b1 <= a0 + 1e-9


def test_join_punches_only_on_jumps_and_respect_style():
    segs = [[5, 6], [0, 2], [3, 4]]
    assert cut.join_punches(TOKS, segs, []) == [[0, 2]]          # 6 -> 0 is a jump; 2 -> 3 is continuous
    assert cut.join_punches(TOKS, segs, [{"after": 0, "style": "flash"}]) == []


def test_multi_segment_candidate_kept_runs_and_order():
    c = {"segments": [{"sentences": [40, 41], "role": "hook"}, {"sentences": [5, 8], "role": "context", "drop": [6]},
                      {"sentences": [9, 9], "role": "payoff"}]}
    assert select.kept(c) == [40, 41, 5, 7, 8, 9]
    assert select.runs(select.kept(c)) == [[40, 41], [5, 5], [7, 9]]
    assert not select.is_chronological(c)


def test_rubric_score_and_verdict():
    from rf.common import config
    cfg = config()
    full = {k: 10 for k in cfg["quality"]["rubric"]}
    assert select.rubric_score(full, cfg) == 100.0
    s = dict(full, hook=5, narrative=5, retention=5)         # 45 % of the weight halved
    assert select.rubric_score(s, cfg) == pytest.approx(77.5)
    assert select.verdict(86, cfg) == "strong" and select.verdict(80, cfg) == "revise" and select.verdict(60, cfg) == "rewrite"


def test_diversity_report_counts():
    r = select.diversity_report([{"structure": "a", "tone": "x"}, {"structure": "a", "tone": "y"}])
    assert r["structure"] == {"a": 2}


def test_selection_overlap_and_weighting():
    a = {"sentences": [0, 9], "drop": []}
    b = {"sentences": [8, 20], "drop": []}
    assert select.overlap(a, b) == pytest.approx(0.2)
    assert select.weighted({"hook": 10, "coherence": 0}, {"hook": 0.5, "coherence": 0.5}) == 5.0
    assert select.runs([1, 2, 3, 6, 7]) == [[1, 3], [6, 7]]


def test_display_tokens_respell_and_drop():
    words = [{"i": 1, "w": "فلو", "s": 0, "e": 0.3}, {"i": 2, "w": "اِ", "s": 0.3, "e": 0.5}, {"i": 3, "w": "خوبه", "s": 0.6, "e": 0.9}]
    out = reels.display_tokens(words, {"captions": {"fixes": {"1": "Flow", "2": ""}}})
    assert [w["w"] for w in out] == ["Flow", "خوبه"]
    assert out[0]["e"] == 0.5


def test_plan_hash_ignores_editorial_notes():
    p = {"segments": [[1, 2]], "editorial": {"rationale": "a"}}
    assert reels.plan_hash(p) == reels.plan_hash(dict(p, editorial={"rationale": "b"}))
    assert reels.plan_hash(p) != reels.plan_hash(dict(p, segments=[[1, 3]]))


def test_cover_and_title_changes_do_not_touch_the_video_hash():
    p = {"segments": [[1, 2]], "cover": {"title": "a"}, "caption": {"text": "x"}, "titles": {"options": []}}
    q = dict(p, cover={"title": "b"}, caption={"text": "y"})
    assert reels.plan_hash(p) == reels.plan_hash(q)
    assert reels.package_hash(p) != reels.package_hash(q)


def test_display_tokens_range_fix_realigns_and_splits_by_length():
    words = [{"i": 10, "w": "کو", "s": 1.0, "e": 1.2}, {"i": 11, "w": "برنتیز", "s": 1.2, "e": 1.6},
             {"i": 12, "w": "و", "s": 1.7, "e": 1.8}]
    out = reels.display_tokens(words, {"captions": {"fixes": {"10-11": "Kubernetes"}}})
    assert [w["w"] for w in out] == ["Kubernetes", "و"]
    assert (out[0]["s"], out[0]["e"]) == (1.0, 1.6)
    out = reels.display_tokens(words, {"captions": {"fixes": {"10-11": "Visual Studio"}}})
    assert [w["w"] for w in out][:2] == ["Visual", "Studio"]
    assert out[0]["s"] == 1.0 and out[1]["e"] == 1.6 and out[0]["e"] == out[1]["s"]
    assert out[0]["est"] and out[1]["est"]
    assert out[0]["e"] - out[0]["s"] == pytest.approx(0.6 * 6 / 12, abs=1e-3)


def test_display_tokens_range_fix_must_be_one_run_of_the_cut():
    words = [{"i": 10, "w": "a", "s": 0, "e": 1}, {"i": 20, "w": "b", "s": 1, "e": 2}]
    with pytest.raises(SystemExit):
        reels.display_tokens(words, {"captions": {"fixes": {"10-11": "x"}}})


def test_display_tokens_keep_edit_order_of_reordered_segments():
    words = [{"i": 50, "w": "پنجاه", "s": 0.0, "e": 0.4}, {"i": 3, "w": "سه", "s": 0.5, "e": 0.9}]
    assert [w["i"] for w in reels.display_tokens(words, {})] == [50, 3]


def test_srt_cues_break_at_sentence_end_and_pauses_and_do_not_overlap():
    words = [{"w": "سلام.", "s": 0, "e": 0.4}, {"w": "این", "s": 0.5, "e": 0.7}, {"w": "تست", "s": 0.8, "e": 1.0},
             {"w": "است", "s": 2.0, "e": 2.3}]
    cues = deliver.srt_cues(words)
    assert [c[2] for c in cues] == ["سلام.", "این تست", "است"]
    for (a0, b0, _), (a1, _, _) in zip(cues, cues[1:]):
        assert b0 <= a1


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not on PATH")
def test_mean_rgb_detects_a_red_blue_swap(tmp_path):
    src = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xE2784B:s=320x240:d=1", "-pix_fmt", "yuv420p",
                    "-colorspace", "bt709", str(src)], check=True)
    ok = cut.mean_rgb(str(src), 0.2, "null")
    swapped = cut.mean_rgb(str(src), 0.2, "colorchannelmixer=rr=0:rb=1:br=1:bb=0")
    assert ok[0] > ok[2] + 60                     # orange: red well above blue
    assert max(abs(x - y) for x, y in zip(ok, swapped)) > 4.0


def test_srt_short_cue_never_overlaps_the_next():
    words = [{"w": "یک", "s": 0.0, "e": 0.2}, {"w": "دو.", "s": 0.25, "e": 0.3}, {"w": "سه", "s": 0.5, "e": 0.9}]
    cues = deliver.srt_cues(words)
    for (a0, b0, _), (a1, _, _) in zip(cues, cues[1:]):
        assert b0 <= a1
