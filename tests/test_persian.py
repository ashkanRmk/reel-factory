import re

from rf import persian as fa


def test_normalize_text_chars_digits_zwnj_punct():
    out = fa.normalize_text("من مي خواهم 3 تا كتاب ها رو بخونم ?")
    assert out == "من می‌خواهم ۳ تا کتاب‌ها رو بخونم؟"


def test_normalize_keeps_latin_terms_and_their_digits():
    out = fa.normalize_text("با GPT-4 کار کردم")
    assert "GPT-4" in out


def test_bidi_html_isolates_latin_runs():
    h = fa.bidi_html("وارد Flow بشیم")
    assert '<bdi dir="ltr" class="lt">Flow</bdi>' in h
    assert h.startswith("وارد")


def test_tokens_html_groups_consecutive_latin_tokens():
    h = fa.tokens_html(["با", "Visual", "Studio", "کار", "GPT", "4"])
    islands = re.findall(r'<bdi dir="ltr"[^>]*>(.*?)</bdi>', h)
    assert len(islands) == 2
    assert "Visual" in islands[0] and "Studio" in islands[0]
    assert "GPT" in islands[1] and "4" in islands[1]


def test_srt_line_wraps_persian_in_rlm_only():
    assert fa.srt_line("سلام Flow") == "‏سلام Flow‏"
    assert fa.srt_line("hello") == "hello"


def test_apply_terms_merges_a_multi_token_match(tmp_path):
    tsv = tmp_path / "t.tsv"
    tsv.write_text("# c\nویژوال استودیو\tVisual Studio\n", encoding="utf-8")
    rules = fa.load_terms(str(tsv))
    toks = [{"w": "با", "s": 0, "e": 0.2, "p": 1}, {"w": "ویژوال", "s": 0.3, "e": 0.6, "p": 0.9},
            {"w": "استودیو", "s": 0.6, "e": 1.0, "p": 0.8}, {"w": "کار", "s": 1.1, "e": 1.3, "p": 1}]
    out = fa.apply_terms(toks, rules)
    assert [t["w"] for t in out] == ["با", "Visual Studio", "کار"]
    m = out[1]
    assert (m["s"], m["e"], m["p"]) == (0.3, 1.0, 0.8)
    assert m["raw"] == "ویژوال استودیو"


def test_join_split_affixes():
    toks = [{"w": "می", "s": 0, "e": 0.1}, {"w": "خوام", "s": 0.1, "e": 0.4}, {"w": "کتاب", "s": 0.5, "e": 0.8},
            {"w": "ها", "s": 0.8, "e": 0.9}]
    out = fa.join_split_affixes(toks)
    assert [t["w"] for t in out] == ["می‌خوام", "کتاب‌ها"]
    assert out[0]["e"] == 0.4 and out[1]["e"] == 0.9
