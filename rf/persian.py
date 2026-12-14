"""Persian text: character normalisation, ZWNJ, digits, punctuation, bidi-safe HTML and SRT lines, and term fixes on
timed tokens (a multi-word Whisper transliteration becomes one token with the first word's start and the last one's end).

Everything here is pure and deterministic (tests/test_persian.py).
"""
from __future__ import annotations

import html
import re

ZWNJ = "‌"
RLM = "‏"
FA = "؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿"
FA_LETTER = re.compile(f"[{FA}]")
LATIN_LETTER = re.compile(r"[A-Za-z]")
CHAR_MAP = str.maketrans({"ي": "ی", "ك": "ک", "ى": "ی", "ۀ": "هٔ", "ـ": None,
                          "٠": "۰", "١": "۱", "٢": "۲", "٣": "۳", "٤": "۴", "٥": "۵", "٦": "۶", "٧": "۷", "٨": "۸", "٩": "۹"})
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
LAT_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
# suffixes written with a ZWNJ after the stem (not "ای": as a separate word it is usually the vocative / "a")
SUFFIX = r"(?:ها|های|هایی|هایم|هایت|هایش|هایمان|هایتان|هایشان|تر|ترین)"
# words a caption card should not end on (it reads as a dangling phrase)
FUNCTION_WORDS = {"و", "که", "به", "از", "در", "با", "را", "رو", "این", "اون", "آن", "یه", "یک", "برای", "تا", "اگه", "اگر",
                  "ولی", "اما", "یا", "هم", "می", "نمی", "چون", "بر", "بی", "توی", "تو", "مثل", "روی", "یعنی", "پس",
                  "the", "a", "an", "to", "of", "and", "in", "on", "for", "with", "or"}


END_PUNCT = re.compile(r"[.!?؟…]$")


def strip_punct(s: str) -> str:
    return (s or "").strip("،؛؟.!?,;:«»\"'()…")


def has_persian(s: str) -> bool:
    return bool(FA_LETTER.search(s or ""))


def has_latin(s: str) -> bool:
    return bool(LATIN_LETTER.search(s or ""))


def direction(s: str) -> str:
    """rtl when the text has any Persian letter (a Persian sentence with English terms is still a Persian sentence)"""
    return "rtl" if has_persian(s) else "ltr"


def normalize_chars(s: str) -> str:
    """Arabic code points -> Persian ones (ي ك ى ٠-٩), no tatweel, single spaces"""
    s = (s or "").translate(CHAR_MAP)
    s = re.sub(r"[ \t ]+", " ", s)
    return s.strip()


def fix_zwnj(s: str) -> str:
    """می / نمی prefixes and plural / comparative suffixes joined with a ZWNJ (نیم‌فاصله), never a space"""
    s = re.sub(rf"(^|[\s{ZWNJ}])(ن?می) +(?=[{FA}])", rf"\1\2{ZWNJ}", s)
    s = re.sub(rf"(?<=[{FA}]) +({SUFFIX})(?=$|[\s،؛؟.!:)»])", rf"{ZWNJ}\1", s)
    s = re.sub(f"{ZWNJ}+", ZWNJ, s)
    return re.sub(rf" ?{ZWNJ} ?", ZWNJ, s)


def fix_punct(s: str) -> str:
    """Persian punctuation in Persian text (، ؛ ؟), no space before punctuation, one after"""
    if not has_persian(s):
        return s
    s = re.sub(r"(?<![A-Za-z0-9]),(?![0-9])", "،", s)
    s = re.sub(r"(?<![A-Za-z0-9]);", "؛", s)
    s = re.sub(r"\?", "؟", s)
    s = re.sub(r"\s+([،؛؟.!:])", r"\1", s)
    s = re.sub(r"([،؛؟!])(?=[^\s\d»)])", r"\1 ", s)
    return s


def persian_digits(s: str) -> str:
    """ASCII digits -> Persian digits in Persian text, except inside a Latin token (GPT-4, H264, v2.1, 4K)"""
    if not has_persian(s):
        return s
    out = []
    for tok in re.split(r"(\s+)", s):
        out.append(tok if has_latin(tok) else tok.translate(FA_DIGITS))
    return "".join(out)


def latin_digits(s: str) -> str:
    return (s or "").translate(LAT_DIGITS)


def normalize_text(s: str, digits: bool = True) -> str:
    """the display form of a Persian line: characters, ZWNJ, punctuation, digits"""
    s = fix_punct(fix_zwnj(normalize_chars(s)))
    return persian_digits(s) if digits else s


# a run of Latin text inside a Persian line: letters / digits joined by spaces and the usual tech punctuation
LATIN_RUN = re.compile(r"[A-Za-z0-9@#][A-Za-z0-9@#&+._/\-:']*(?: +[A-Za-z0-9@#][A-Za-z0-9@#&+._/\-:']*)*(?<![.:\-])")


def bidi_html(s: str, emphasis: set[int] | None = None, cls: str = "lt") -> str:
    """HTML-escaped text where every Latin run is an isolated LTR island (<bdi dir="ltr">), so "از Docker و CI/CD
    استفاده" keeps its word order in an RTL line. Latin runs also get class `cls` (the Latin face / size tweak)."""
    s = s or ""
    out, last = [], 0
    for m in LATIN_RUN.finditer(s):
        out.append(html.escape(s[last:m.start()], quote=False))
        out.append(f'<bdi dir="ltr" class="{cls}">{html.escape(m.group(0), quote=False)}</bdi>')
        last = m.end()
    out.append(html.escape(s[last:], quote=False))
    return "".join(out)


def _ascii_digits(tok: str) -> bool:
    return bool(re.fullmatch(r"[0-9][0-9.,:%/\-]*", tok))


def tokens_html(tokens: list[str], emph: list[bool] | None = None, cls: str = "lt", em_cls: str = "em",
                word_ids: list[str] | None = None) -> str:
    """display tokens of one caption -> RTL-safe HTML. Consecutive Latin tokens share ONE LTR island (two islands would
    swap places in an RTL line: "Visual Studio" would read "Studio Visual"); an ASCII number next to a Latin word joins
    it ("GPT 4"), otherwise it becomes Persian digits. Emphasised tokens get <span class=em> inside their island.

    word_ids (karaoke): every token becomes <span class="w" id=ID>word<span class="f" id=IDf><span>word</span></span></span>:
    a WHOLE word per span (never a part of a word, so Persian letters keep their joined forms); the overlay `.f` holds the
    same word in the accent and is revealed by its opacity (color mode) or its width from the reading edge (fill mode:
    right for Persian, left inside an English island). Nothing in the line changes size, nothing moves; no clip-path or
    filter per word (HyperFrames captures black frames when a page carries too many of those)."""
    emph = emph or [False] * len(tokens)
    lat = []
    for k, t in enumerate(tokens):
        if has_persian(t):
            lat.append(False)
        elif has_latin(t):
            lat.append(True)
        elif _ascii_digits(t):
            lat.append((k > 0 and has_latin(tokens[k - 1]) and not has_persian(tokens[k - 1])) or
                       (k + 1 < len(tokens) and has_latin(tokens[k + 1]) and not has_persian(tokens[k + 1])))
        else:
            lat.append(False)
    groups = []
    for k, (t, e, l_) in enumerate(zip(tokens, emph, lat)):
        if l_ and groups and groups[-1][0]:
            groups[-1][1].append((t, e, k))
        else:
            groups.append([l_, [(t, e, k)]])

    def word(h, k, ltr):
        if word_ids is None:
            return h
        i = word_ids[k]
        return f'<span class="w{" ltr" if ltr else ""}" id="{i}">{h}<span class="f" id="{i}f" aria-hidden="true"><span>{h}</span></span></span>'
    out = []
    for is_lat, items in groups:
        if is_lat:
            inner = " ".join(word(f'<span class="{em_cls}">{html.escape(t, quote=False)}</span>' if e and word_ids is None
                                  else html.escape(t, quote=False), k, True) for t, e, k in items)
            out.append(f'<bdi dir="ltr" class="{cls}">{inner}</bdi>')
        else:
            for t, e, k in items:
                if not has_latin(t):
                    t = t.translate(FA_DIGITS)
                h = bidi_html(t, cls=cls)
                out.append(word(f'<span class="{em_cls}">{h}</span>' if e and word_ids is None else h, k, False))
    return " ".join(out)


def srt_line(s: str) -> str:
    """an SRT text line that a player lays out right to left even when it starts or ends with an English term"""
    s = s.strip()
    return f"{RLM}{s}{RLM}" if has_persian(s) else s


# ------------------------------------------------------------------ term fixes on timed tokens
def load_terms(path: str) -> list[tuple[re.Pattern, str]]:
    """config/terms-fa-en.tsv: `<regex>\\t<replacement>` per line, # comments; applied in file order"""
    rules = []
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#") or "\t" not in line:
            continue
        pat, rep = line.split("\t", 1)
        rules.append((re.compile(rf"(?<![\w{ZWNJ}])(?:{normalize_chars(pat)})(?![\w{ZWNJ}])"), rep.strip()))
    return rules


def apply_terms(tokens: list[dict], rules) -> list[dict]:
    """tokens [{w, s, e, p, ...}] -> tokens with every rule applied on the joined text. A match that spans several tokens
    merges them into one (s of the first, e of the last, p = the lowest); the raw words stay in `raw`."""
    toks = [dict(t, raw=t.get("raw", t["w"])) for t in tokens]
    for rx, rep in rules:
        while True:
            text, spans, pos = [], [], 0
            for t in toks:
                spans.append((pos, pos + len(t["w"])))
                text.append(t["w"])
                pos += len(t["w"]) + 1
            joined = " ".join(text)
            hit = None
            for m in rx.finditer(joined):
                first = next(i for i, (a, b) in enumerate(spans) if b > m.start())
                last = max(i for i, (a, b) in enumerate(spans) if a < m.end())
                new = joined[spans[first][0]:m.start()] + rx.sub(rep, m.group(0)) + joined[m.end():spans[last][1]]
                if new != " ".join(text[first:last + 1]):
                    hit = (first, last, new)
                    break
            if not hit:
                break
            first, last, new = hit
            merged = dict(toks[first], w=new.strip(), e=toks[last]["e"],
                          p=min(t.get("p", 1.0) for t in toks[first:last + 1]),
                          raw=" ".join(t["raw"] for t in toks[first:last + 1]))
            toks[first:last + 1] = [merged]
    return toks


def join_split_affixes(tokens: list[dict]) -> list[dict]:
    """Whisper sometimes emits "می" / "نمی" or "ها" / "های" as tokens of their own: glue them to their stem with a ZWNJ"""
    out = []
    for t in tokens:
        w = t["w"]
        if out and re.fullmatch(SUFFIX, w) and has_persian(out[-1]["w"]) and not re.search(r"[،؛؟.!]$", out[-1]["w"]):
            out[-1] = dict(out[-1], w=out[-1]["w"] + ZWNJ + w, e=t["e"], raw=out[-1].get("raw", out[-1]["w"]) + " " + t.get("raw", w))
            continue
        if out and out[-1]["w"] in ("می", "نمی") and has_persian(w):
            out[-1] = dict(out[-1], w=out[-1]["w"] + ZWNJ + w, e=t["e"], raw=out[-1].get("raw", out[-1]["w"]) + " " + t.get("raw", w))
            continue
        out.append(dict(t))
    return out
