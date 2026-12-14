"""Stage 7: the reel's HyperFrames page from its plan.json, on Ghost Editor's talking-head base (scripts/lib/facereel.py:
the plate as shot, the voice, word-timed GSAP, SFX levelled against this voice, the face guard and the talking-head
budgets that FAIL the build). This module adds what a Persian channel needs and Ghost Editor does not have: RTL
typography (Estedad, Latin runs isolated in Inter), word-level karaoke captions that follow the real word times, and a
library of components in ten style packs (brand/styles.json) adapted from Ghost Editor's recipes. No per-reel code:
every reel is data (plan.json).

Style: plan.style = {"id": "<pack>", "why": "...", "mix": ["<second pack>"]}; a beat may set "style": "<pack>" (at most
two packs in one reel). The pack sets the card / page look, the caption highlight mode, the motion and the sounds.

Components (plan.json "beats"; times are token indices from the reel's words.md, `from`..`to` inclusive; every beat
carries `purpose` (understand | reinforce | curiosity | emotion | pacing | attention | payoff) and `why`):
  hook       top band above the head: kicker + promise line + an accent rule (the first seconds)
  term       chest card: an English technical term exactly as engineers write it + its Persian gloss
  list       chest card: numbered points, each landing on its spoken word (`items`: [{"at": i, "text": "..."}])
  number     chest hero: a number the speaker says + a one-line label (only real, spoken numbers)
  counter    chest hero: a spoken number that counts up to its value (`value` number, `display`, `label`)
  compare    two sides (myth / reality, before / after, A / B): `a` {title, items?, at}, `b` {...}, `strike_at`
  diagram    nodes and arrows drawn as they are said: `nodes` [{"at": i, "text": "..."}], `layout` flow | row | cycle
  chart      bars grown as they are said: `bars` [{"label", "value", "display", "at"}], `unit`, `source` (required)
  code       an editor window typing `lines` (LTR), `file`, optional `highlight` line
  ui         a generic app window: `app`, `prompt`, `lines` (an illustration, never a fake screenshot of a real product)
  kinetic    the speaker's own words from..to, word by word on their spoken times, big (page or top band)
  quote      a full-screen pull quote of the speaker's exact words from..to (verbatim by construction)
  statement  full-screen page, one distilled sentence (`variant`: "question" adds the big ؟)
  broll      a framed still or clip (`src` under the reel's broll/, `source`, `license`; see rf assets)
Components with `where`: chest (a card under the chin) | page (full screen, the face off for <= the pack's page_cap)
| auto (chest when it fits, else page).
Joins between non-contiguous segments (plan "joins"): punch (framing change, done in the cut), flash (a short paper
flash), cut (a plain cut, when it already flows), cover (a full-screen / chest beat must span the join).
Captions run under everything except chest cards and pages, which hide them while up.
"""
from __future__ import annotations

import html
import os
import shutil
import sys

from . import persian as fa
from .common import ROOT, brand as load_brand, ghost, load_json

G = ghost()
sys.path.insert(0, os.path.join(G, "scripts", "lib"))
from facereel import SAFE, BuildError, Reel, W, probe_duration, r3  # noqa: E402

SEC = {"hook", "term", "list", "number", "counter", "compare", "diagram", "chart", "code", "ui", "kinetic", "quote",
       "statement", "broll"}
PURPOSES = {"understand", "reinforce", "curiosity", "emotion", "pacing", "attention", "payoff"}
PAGE_KINDS = {"statement", "quote"}


def styles():
    s = load_json(os.path.join(ROOT, "brand", "styles.json"))
    return {k: v for k, v in s.items() if not k.startswith("_")}


# the look of each card / page kind: background, text, secondary text, hairline
CARD = {
    "paper": ("%PAPER%", "%INK%", "rgba(10,10,11,.66)", "rgba(10,10,11,.12)"),
    "ink": ("#0A0A0B", "#FFFFFF", "rgba(255,255,255,.68)", "rgba(255,255,255,.16)"),
    "navy": ("#14213D", "#FFFFFF", "rgba(255,255,255,.72)", "rgba(255,255,255,.16)"),
    "hud": ("rgba(4,18,26,.82)", "#E8FBFF", "rgba(200,245,255,.72)", "rgba(92,225,230,.35)"),
    "board": ("#FBFBF8", "#1B1B1F", "rgba(27,27,31,.64)", "rgba(27,27,31,.14)"),
    "glass": ("rgba(14,14,16,.58)", "#FFFFFF", "rgba(255,255,255,.74)", "rgba(255,255,255,.18)"),
    "dark": ("#0E1013", "#F2F4F5", "rgba(242,244,245,.66)", "rgba(255,255,255,.12)"),
}
PAGE = {"plain": "paper", "grid": "paper", "paper-lines": "paper", "ink": "ink", "navy": "navy", "hud": "hud",
        "board": "board", "dark": "dark"}


def font_faces(B, P):
    os.makedirs(os.path.join(P, "assets", "fonts"), exist_ok=True)
    fam, out_ = B["type"]["family"], []
    rng = {"fa": "U+0600-06FF, U+0750-077F, U+200C-200F, U+2010-2011, U+204F, U+2E41, U+FB50-FDFF, U+FE70-FEFF",
           "latin": "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+2000-200B, U+2012-206F, U+20AC, U+2122, U+2212"}
    for script in ("fa", "latin"):
        for wt, f in B["type"][script].items():
            shutil.copy(os.path.join(ROOT, "brand", "fonts", f), os.path.join(P, "assets", "fonts", f))
            out_.append(f'@font-face {{ font-family: "{fam}"; font-weight: {wt}; font-style: normal; '
                        f'src: url(assets/fonts/{f}) format("woff2"); unicode-range: {rng[script]}; font-display: block; }}')
    mono = os.path.join(G, "templates", "fonts", "jetbrains-mono-latin.woff2")
    if os.path.exists(mono):
        shutil.copy(mono, os.path.join(P, "assets", "fonts", "jetbrains-mono-latin.woff2"))
        out_.append('@font-face { font-family: "Mono"; font-weight: 100 800; src: url(assets/fonts/jetbrains-mono-latin.woff2) format("woff2"); font-display: block; }')
    return "\n".join(out_)


CSS = """
#cam, #cam video { position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; }
#cam video { object-fit: cover; }
.b { font-family: "%FAM%", sans-serif; letter-spacing: 0; font-kerning: normal; text-rendering: optimizeLegibility; }
.lt { font-size: %LAT%em; }
.em { color: var(--acc); }
.mono { font-family: "Mono", Menlo, monospace; direction: ltr; text-align: left; }
/* captions: the phrase stays put; only an overlay's opacity / width changes as the words are said (no layout shift) */
.cap { position: absolute; left: %ML%px; right: %MR%px; text-align: center; direction: rtl; unicode-bidi: isolate;
       color: #fff; font-size: %CS%px; font-weight: %CW%; line-height: 1.42; opacity: 0;
       -webkit-text-stroke: 0.09em rgba(8,8,10,.78); paint-order: stroke fill;
       text-shadow: 0 2px 18px rgba(0,0,0,.6), 0 0 4px rgba(0,0,0,.7); }
.cap .w { position: relative; display: inline-block; white-space: nowrap; }
.cap.k-color .w { color: rgba(255,255,255,var(--up)); }
.cap .w .f { position: absolute; top: 0; bottom: 0; right: 0; width: 100%; overflow: hidden; white-space: nowrap; color: var(--acc);
              text-shadow: none; pointer-events: none; }
.cap .w.ltr .f { right: auto; left: 0; }
.cap .w .f > span { position: absolute; top: 0; right: 0; white-space: nowrap; }
.cap .w.ltr .f > span { right: auto; left: 0; }
.cap.k-fill .w .f { width: 0%; }
.cap.k-color .w .f { opacity: 0; }
.cap.box span.ct { background: rgba(10,10,11,.62); padding: 6px 22px 10px; border-radius: 18px; -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.hook { position: absolute; right: %ML%px; left: %MR%px; direction: rtl; text-align: right; color: #fff; opacity: 0;
        text-shadow: 0 2px 14px rgba(0,0,0,.5); }
.hook .k { font-size: 30px; font-weight: 500; opacity: .9; display: flex; align-items: center; gap: 14px; }
.hook .k i { width: 16px; height: 16px; background: var(--acc); display: inline-block; }
.hook .h { font-size: 66px; font-weight: 800; line-height: 1.3; margin-top: 10px; }
.hook .rule { height: 3px; background: var(--acc); margin-top: 18px; transform-origin: right center; width: 100%; }
/* cards: one structure, the style pack sets the colours through variables */
.card { position: absolute; left: %MR%px; right: %ML%px; background: var(--bg); color: var(--fg); border-radius: var(--rad);
        direction: rtl; padding: 34px 44px 38px; opacity: 0; box-shadow: 0 18px 60px rgba(0,0,0,.28); box-sizing: border-box; }
.card.c-hud { border: 2px solid var(--line); box-shadow: 0 0 40px rgba(92,225,230,.18); }
.card.c-glass { -webkit-backdrop-filter: blur(18px); backdrop-filter: blur(18px); }
.card.c-board { border: 3px solid var(--fg); box-shadow: 6px 8px 0 rgba(0,0,0,.18); }
.card .idx { display: flex; align-items: center; gap: 14px; font-size: 26px; font-weight: 500; color: var(--sub); }
.card .idx i { width: 14px; height: 14px; background: var(--acc); display: inline-block; }
.card .idx b { flex: 1; height: 2px; background: var(--line); }
.card .term { direction: ltr; text-align: left; font-size: 76px; font-weight: 700; line-height: 1.15; margin-top: 18px; }
.card .gloss { font-size: 42px; font-weight: 500; line-height: 1.45; margin-top: 10px; color: var(--sub); }
.card .ttl { font-size: 40px; font-weight: 800; line-height: 1.4; margin-top: 14px; }
.card .ttl.hk { font-size: 52px; line-height: 1.3; margin-top: 8px; }
.card.hkc { padding: 22px 40px 26px; }
.card.step .ttl { font-size: 52px; line-height: 1.3; margin-top: 12px; }
.card.step .cur { position: relative; margin-top: 16px; }
.card.step .it { position: absolute; top: 0; right: 0; left: 0; display: flex; gap: 22px; align-items: baseline; font-size: 60px;
                 font-weight: 700; line-height: 1.2; opacity: 0; }
.card.step .it .n { color: var(--acc); font-weight: 800; min-width: 52px; }
.card .cnt { font-size: 26px; font-weight: 500; color: var(--sub); direction: ltr; }
.card .v { font-weight: 800; line-height: 1.1; white-space: nowrap; margin-top: 6px; position: relative; }
.card .v .s { position: absolute; right: 0; top: 0; opacity: 0; }
.card .l { font-size: 38px; font-weight: 500; line-height: 1.35; color: var(--sub); }
/* compare */
.cmp { display: flex; gap: 22px; margin-top: 18px; }
.cmp .side { flex: 1; border-radius: calc(var(--rad) * .6); padding: 20px 22px 24px; background: var(--tint); opacity: 0; position: relative; }
.cmp .side.b2 { outline: 3px solid var(--acc); }
.cmp .side h4 { margin: 0; font-size: 44px; font-weight: 800; line-height: 1.3; position: relative; display: inline-block; }
.cmp .side .k { font-size: 24px; font-weight: 500; color: var(--sub); margin-bottom: 6px; }
.cmp .side p { margin: 10px 0 0; font-size: 34px; font-weight: 500; line-height: 1.4; color: var(--sub); }
.cmp .sk { background-image: linear-gradient(var(--acc), var(--acc)); background-repeat: no-repeat; background-position: right 58%;
            background-size: 0% 7px; -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.cmp .vs { align-self: center; font-size: 30px; font-weight: 800; color: var(--acc); }
/* diagram */
.dg { position: relative; margin-top: 14px; }
.dg .node { position: absolute; box-sizing: border-box; display: flex; align-items: center; justify-content: center; text-align: center;
            padding: 10px 18px; border-radius: calc(var(--rad) * .55); background: var(--tint); border: 3px solid var(--fg);
            font-size: 38px; font-weight: 700; line-height: 1.3; opacity: 0; }
.dg .node.last { border-color: var(--acc); background: var(--acc); color: var(--on-acc); }
.dg svg { position: absolute; left: 0; top: 0; overflow: visible; }
.dg svg path { fill: none; stroke: var(--fg); stroke-width: 5; stroke-linecap: round; stroke-linejoin: round; }
/* chart */
.ch .bar { display: flex; align-items: center; gap: 18px; margin-top: 16px; opacity: 0; }
.ch .bar .lb { width: 230px; font-size: 32px; font-weight: 600; line-height: 1.25; text-align: right; }
.ch .bar .tr { flex: 1; height: 54px; background: var(--tint); border-radius: 10px; position: relative; overflow: hidden; }
.ch .bar .fl { position: absolute; right: 0; left: 0; top: 0; bottom: 0; background: var(--fg); border-radius: 10px; transform-origin: right center; transform: scaleX(0); }
.ch .bar.hi .fl { background: var(--acc); }
.ch .bar .vl { min-width: 120px; font-size: 36px; font-weight: 800; text-align: left; direction: ltr; }
.ch .srcl { margin-top: 14px; font-size: 22px; color: var(--sub); direction: ltr; text-align: left; }
/* code + ui windows */
.win { border-radius: calc(var(--rad) * .7); overflow: hidden; background: #0F1115; color: #E6E6E6; margin-top: 16px; }
.win .bar { height: 54px; display: flex; align-items: center; gap: 12px; padding: 0 22px; background: #1A1D23; direction: ltr; }
.win .bar i { width: 16px; height: 16px; border-radius: 50%; background: #3A3F48; display: inline-block; }
.win .bar span { margin-left: 12px; font-size: 24px; color: #9AA0A6; font-family: "Mono", Menlo, monospace; }
.win .code { padding: 22px 26px 26px; font-size: 32px; line-height: 1.5; }
.win .code .ln { white-space: pre; clip-path: inset(0 100% 0 0); }
.win .code .ln.hl { background: rgba(255,255,255,.08); color: #fff; }
.win .code .ln .c { color: #7F8794; }
.win .ui { padding: 24px 26px 28px; direction: rtl; }
.win .ui .pr { display: inline-block; max-width: 86%; background: #2A2F38; color: #fff; padding: 14px 22px; border-radius: 22px;
               font-size: 34px; line-height: 1.45; opacity: 0; }
.win .ui .rs { margin-top: 18px; font-size: 32px; line-height: 1.5; color: #D8DCE1; opacity: 0; }
.win .ui .rs b { color: var(--acc); }
.tagx { position: absolute; left: 24px; bottom: 14px; font-size: 20px; color: var(--sub); }
/* pages */
.page { position: absolute; inset: 0; background: var(--bg); color: var(--fg); direction: rtl; opacity: 0; }
.page.g-grid .bgx { position: absolute; inset: 0; background-image: linear-gradient(to left, var(--line) 2px, transparent 2px);
              background-size: 150px 100%; background-position: right %ML%px top 0; }
.page.g-paper-lines .bgx { position: absolute; inset: 0; background-image: linear-gradient(to bottom, var(--line) 2px, transparent 2px);
              background-size: 100% 96px; }
.page.g-hud .bgx { position: absolute; inset: 0; background-image: radial-gradient(rgba(92,225,230,.25) 2px, transparent 2px);
              background-size: 48px 48px; }
.page.g-board .bgx { position: absolute; inset: 40px; border: 4px solid rgba(27,27,31,.1); border-radius: 18px; }
.page .no { position: absolute; right: %ML%px; top: 260px; font-size: 34px; font-weight: 500; color: var(--acc); }
.page .rl { position: absolute; right: %ML%px; left: %ML%px; top: 330px; height: 3px; background: var(--fg); transform-origin: right center; }
.page .st { position: absolute; right: %ML%px; left: %MR%px; top: 420px; font-size: 92px; font-weight: 800; line-height: 1.32;
            transform-origin: right top; }
.page .st .w { display: inline-block; opacity: 0; }
.page .st .w.em { color: var(--acc); }
.page .qm { position: absolute; left: %ML%px; bottom: 360px; font-size: 520px; font-weight: 800; line-height: 1; color: var(--acc); opacity: .9; }
.page .ql { position: absolute; right: %ML%px; top: 330px; font-size: 220px; font-weight: 800; line-height: 1; color: var(--acc); }
.page .ft { position: absolute; right: %ML%px; bottom: 470px; font-size: 30px; font-weight: 500; color: var(--sub); }
.page .body { position: absolute; right: %ML%px; left: %MR%px; top: 420px; }
.card.inpage { position: relative; left: auto; right: auto; opacity: 1; box-shadow: none; background: transparent; padding: 0; border: 0; }
.kin { position: absolute; right: %ML%px; left: %MR%px; direction: rtl; text-align: right; color: #fff; font-weight: 800;
       line-height: 1.25; text-shadow: 0 2px 18px rgba(0,0,0,.55); }
.kin .w, .page .kw { display: inline-block; opacity: 0; }
.broll { position: absolute; border-radius: 26px; overflow: hidden; opacity: 0; box-shadow: 0 18px 60px rgba(0,0,0,.35); background: #111; }
.broll img, .broll video { width: 100%; height: 100%; object-fit: cover; display: block; }
.broll .src { position: absolute; left: 14px; bottom: 10px; font-size: 20px; color: rgba(255,255,255,.8); direction: ltr;
              text-shadow: 0 1px 4px rgba(0,0,0,.8); }
.flash { position: absolute; inset: 0; background: %PAPER%; opacity: 0; pointer-events: none; }
"""


def hexrgb(c):
    c = c.lstrip("#")
    return tuple(int(c[k:k + 2], 16) for k in (0, 2, 4)) if len(c) == 6 else (226, 120, 75)


def on_color(c):
    r, g, b = hexrgb(c)
    return "#0A0A0B" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#FFFFFF"


class PersianReel(Reel):
    def __init__(self, project, plan, edit_tokens, fps, edl=None):
        super().__init__(project, plate="assets/plate.mp4", voice="assets/voice.wav", words="build/words.json", fps=fps, tail=0.45)
        self.plan, self.B = plan, load_brand()
        self.toks = edit_tokens
        self.by = {}
        for t in edit_tokens:                      # a token split by a fix keeps its index: the first word starts it,
            if t["i"] in self.by:                  # the last one ends it
                self.by[t["i"]] = dict(self.by[t["i"]], e=t["e"])
            else:
                self.by[t["i"]] = t
        self.layers = {"top": [], "chest": [], "page": [], "caps": [], "fx": []}
        self.hide = []          # caption-off windows
        self.capfloor = []      # (a, b, y): captions sit at or below y while a chest card is up
        self.n = 0
        self.edl = edl or {}
        self.packs = styles()
        st = plan.get("style") or {}
        self.style_id = st.get("id") or "clean-os"
        if self.style_id not in self.packs:
            raise BuildError(f"style {self.style_id!r} is not a pack in brand/styles.json ({', '.join(sorted(self.packs))})")
        self.S = self.packs[self.style_id]
        self.used = {self.style_id}
        self.windows = []       # (a, b, kind, bid) of every component: for join cover checks
        self.page_full = []

    # ---------------------------------------------------------------- style
    def pack(self, bt=None):
        sid = (bt or {}).get("style") or self.style_id
        if sid not in self.packs:
            raise BuildError(f"beat style {sid!r} is not a pack in brand/styles.json")
        self.used.add(sid)
        return sid, self.packs[sid]

    def accent(self, S=None):
        return (S or self.S).get("accent") or self.B["colors"]["accent"]

    def vars(self, kind, S):
        bg, fg, sub, line = CARD[kind]
        bg = bg.replace("%PAPER%", self.B["colors"]["paper"])
        fg = fg.replace("%INK%", self.B["colors"]["ink"])
        acc = self.accent(S)
        tint = "rgba(255,255,255,.08)" if fg.upper().startswith("#F") or fg.upper().startswith("#E") else "rgba(10,10,11,.05)"
        return (f"--bg:{bg};--fg:{fg};--sub:{sub};--line:{line};--acc:{acc};--on-acc:{on_color(acc)};--tint:{tint};"
                f"--rad:{S.get('radius', 28)}px")

    # ---------------------------------------------------------------- plumbing
    def held_plate(self):
        """the plate from cut.py already holds its last frame for the tail: no second encode"""
        if probe_duration(self.plate_src) + 1e-3 < self.T:
            raise BuildError(f"the plate ({probe_duration(self.plate_src):.2f} s) is shorter than the reel ({self.T:.2f} s): re-run rf cut")
        return self.rel(self.plate_src)

    def at(self, i, end=False, what=""):
        if i not in self.by:
            raise BuildError(f"token {i} is not in this reel's cut ({what}); use the indices in words.md")
        return self.by[i]["e" if end else "s"]

    def disp(self, s):
        return fa.normalize_text(s)

    def h(self, s):
        """plan text -> RTL-safe HTML (Latin runs isolated)"""
        return fa.bidi_html(self.disp(s))

    def chest_room(self, a, b):
        return self.zones(a, b)["chest"][3]

    def chest_top(self, a, b, need):
        z = self.zones(a, b)["chest"]
        if z[3] < need:
            raise BuildError(f"no room for a {need}px card under the chin over {a:.2f}-{b:.2f} s (chest band {z[3]}px)")
        return z[1] + min(40, (z[3] - need) // 3)

    def snd(self, key, at, why, S=None):
        sid = (S or self.S).get("sound", {}).get(key, self.B["sound"].get(key))
        if sid:
            self.sound(sid, at, why)

    def enter(self, sel, a, S=None, rise=None):
        m = (S or self.S)["motion"]
        rise = m["rise"] if rise is None else rise
        if m.get("wipe"):
            self.ft(sel, {"opacity": 1, "clipPath": "inset(0% 0% 0% 100%)"},
                    {"clipPath": "inset(0% 0% 0% 0%)", "duration": m["in"] + 0.06, "ease": m["ease_in"]}, a)
            return
        frm = {"opacity": 0, "y": rise}
        to = {"opacity": 1, "y": 0, "duration": m["in"], "ease": m["ease_in"]}
        if m.get("blur"):
            frm["filter"], to["filter"] = f"blur({m['blur']}px)", "blur(0px)"
        if m.get("punch"):
            frm["scale"], to["scale"] = 1.08, 1
        self.ft(sel, frm, to, a)

    def leave(self, sel, b, S=None):
        m = (S or self.S)["motion"]
        self.tween(sel, {"opacity": 1}, {"opacity": 0, "duration": m["out"], "ease": m["ease_out"]}, b - m["out"])

    def card_open(self, bid, top, S, extra_cls="", kind=None):
        k = kind or S.get("card", "paper")
        return f'<div class="card b c-{k} {extra_cls}" id="{bid}" style="top:{top}px;{self.vars(k, S)}">'

    def cap_box_h(self):
        return 2 * int(self.B["type"]["caption_size"] * 1.42) + 16

    def chest_card(self, bid, a, b, need, inner, S, kind, label, extra_cls="", sound="card"):
        """a card under the chin. When the chest band holds the card AND a caption below it, the captions stay (they
        move under the card); only a card too tall for both hides them while it is up."""
        z = self.zones(a, b)["chest"]
        if z[3] < need:
            raise BuildError(f"no room for a {need}px card under the chin over {a:.2f}-{b:.2f} s (chest band {z[3]}px)")
        both = z[3] >= need + self.cap_box_h() + 24
        top = z[1] + (min(20, (z[3] - need - self.cap_box_h() - 24) // 3) if both else min(40, (z[3] - need) // 3))
        self.layers["chest"].append(self.card_open(bid, top, S, extra_cls) + inner + "</div>")
        self.enter(f"#{bid}", a, S)
        self.leave(f"#{bid}", b, S)
        if both:
            self.capfloor.append((a - 0.05, b, top + need + 16))
        else:
            self.hide.append((a - 0.05, b))
        if sound:
            self.snd(sound, a, f"{bid} {kind}", S)
        self.guard(bid, [self.B["grid"]["right_ui_inset"], top, W - 2 * self.B["grid"]["margin"], need], a, b)
        self.windows.append((a, b, kind, bid))
        return top

    def page_open(self, bid, S, cls=""):
        bgk = S.get("page_bg", "plain")
        kind = PAGE.get(bgk, "paper")
        return f'<div class="page b g-{bgk} {cls}" id="{bid}" style="{self.vars(kind, S)}"><div class="bgx"></div>'

    def page_window(self, bid, a, b, S, what, kind):
        cap = float(S.get("page_cap", 2.5))
        b = min(b, a + cap)
        self.ft(f"#{bid}", {"opacity": 1, "clipPath": "inset(100% 0% 0% 0%)"},
                {"clipPath": "inset(0% 0% 0% 0%)", "duration": 0.3, "ease": "power3.out"}, a)
        self.tween(f"#{bid}", {"clipPath": "inset(0% 0% 0% 0%)"}, {"clipPath": "inset(0% 0% 100% 0%)", "duration": 0.24, "ease": "power2.in"}, b - 0.24)
        self.full_screen(bid, a, b, what, cap=cap, din=0.3, dout=0.24)
        self.hide.append((a, b))
        self.snd("page", a, f"{bid} page", S)
        self.windows.append((a, b, kind, bid))
        return b

    def where(self, bt, a, b, need):
        w = bt.get("where", "auto")
        if w == "auto":
            return "chest" if self.chest_room(a, b) >= need else "page"
        return w

    def tok_words(self, i0, i1):
        """the display words of tokens i0..i1 in this reel (edit order; a split token's words all included)"""
        pos0 = next((k for k, t in enumerate(self.toks) if t["i"] == i0), None)
        pos1 = max((k for k, t in enumerate(self.toks) if t["i"] == i1), default=None)
        if pos0 is None or pos1 is None or pos1 < pos0:
            raise BuildError(f"tokens {i0}-{i1} are not one run in this reel's cut")
        return self.toks[pos0:pos1 + 1]

    def page_body(self, bid, S, inner, top):
        """a component laid out on a full-screen page: the same inner markup as its chest card"""
        kind = PAGE.get(S.get("page_bg", "plain"), "paper")
        self.layers["page"].append(self.page_open(bid, S) + f'<div class="body" style="top:{top}px"><div class="card b c-{kind} inpage" '
                                   f'style="{self.vars(kind, S)}">{inner}</div></div></div>')

    # ---------------------------------------------------------------- components
    def hook(self, bid, a, b, bt):
        text, kicker = bt["text"], bt.get("kicker", "")
        _, S = self.pack(bt)
        z = self.zones(a, b)["top"]
        need = 200 if len(self.disp(text)) <= 22 else 290
        if z[3] < need:
            self.notes.append(f"{bid}: no room above the head ({z[3]}px): the hook goes on the chest")
            return self.term(bid, a, b, dict(bt, term=None, gloss=text, title=True))
        top = z[1] + max(0, (z[3] - need) // 2)
        k = f'<div class="k"><i></i>{self.h(kicker)}</div>' if kicker else ""
        self.layers["top"].append(f'<div class="hook b" id="{bid}" style="top:{top}px;--acc:{self.accent(S)}">{k}<div class="h">{self.h(text)}</div>'
                                  f'<div class="rule" id="{bid}r"></div></div>')
        self.enter(f"#{bid}", a, S, rise=10)
        self.ft(f"#{bid}r", {"scaleX": 0}, {"scaleX": 1, "duration": 0.5, "ease": "power2.inOut"}, a + 0.1)
        self.leave(f"#{bid}", b, S)
        self.guard(bid, [self.B["grid"]["right_ui_inset"], top, W - self.B["grid"]["right_ui_inset"] - self.B["grid"]["margin"], need], a, b)
        self.windows.append((a, b, "hook", bid))
        self.beat(bid, "hook", a, b, self.disp(text))

    def term(self, bid, a, b, bt):
        _, S = self.pack(bt)
        term, gloss, kicker, title = bt.get("term"), bt.get("gloss", ""), bt.get("kicker", ""), bt.get("title", False)
        need = (100 + 68 * (1 + len(self.disp(gloss or "")) // 22)) if title else \
            150 + (110 if term else 0) + (62 * (1 + len(self.disp(gloss or "")) // 30) if gloss else 0)
        idx = f'<div class="idx"><i></i>{self.h(kicker)}<b></b></div>' if kicker else '<div class="idx"><i></i><b></b></div>'
        body = (f'<div class="term"><bdi dir="ltr">{html.escape(term)}</bdi></div>' if term else "") + \
               (f'<div class="{"ttl hk" if title else "gloss"}">{self.h(gloss)}</div>' if gloss else "")
        self.chest_card(bid, a, b, need, idx + body, S, "term", term or gloss, extra_cls="hkc" if title else "")
        self.beat(bid, "term", a, b, term or self.disp(gloss))

    def listing(self, bid, a, b, bt):
        """a stepper card: the title, then ONE item at a time in large type, each swapping in on the word that says it"""
        _, S = self.pack(bt)
        title, items = bt.get("title", ""), bt["items"]
        n = len(items)
        per_line = 21
        lines = max(1 + len(self.disp(it["text"])) // per_line for it in items)
        need = 72 + 37 + (80 if title else 0) + 16 + 72 * lines
        fa_n = lambda k: str(k).translate(fa.FA_DIGITS)  # noqa: E731
        its = "".join(f'<div class="it" id="{bid}i{k}"><span class="n">{fa_n(k + 1)}</span><span>{self.h(it["text"])}</span></div>'
                      for k, it in enumerate(items))
        ttl = f'<div class="ttl">{self.h(title)}</div>' if title else ""
        cnt = f'<span class="cnt">{fa_n(n)} مورد</span>'
        inner = f'<div class="idx"><i></i><b></b>{cnt}</div>{ttl}<div class="cur" style="height:{72 * lines}px">{its}</div>'
        self.chest_card(bid, a, b, need, inner, S, "list", title, extra_cls="step", sound=None)
        ts = [max(a + 0.15, self.at(it["at"], what=f"{bid} item {k}") - 0.05) for k, it in enumerate(items)]
        for k in range(n):
            self.ft(f"#{bid}i{k}", {"opacity": 0, "y": 26, "filter": "blur(6px)"},
                    {"opacity": 1, "y": 0, "filter": "blur(0px)", "duration": 0.26, "ease": "power3.out"}, ts[k])
            if k + 1 < n:
                self.tween(f"#{bid}i{k}", {"opacity": 1, "y": 0}, {"opacity": 0, "y": -22, "duration": 0.16, "ease": "power2.in"},
                           max(ts[k] + 0.3, ts[k + 1] - 0.16))
            self.snd("ui", ts[k], f"{bid} item {k + 1}", S)
        self.beat(bid, "list", a, b, self.disp(title or items[0]["text"]), keys=[t + 0.3 for t in ts])

    def _value_size(self, value):
        n = len(self.disp(value))
        return 150 if n <= 6 else (112 if n <= 10 else 84)

    def number(self, bid, a, b, bt):
        _, S = self.pack(bt)
        value, label = bt["value"], bt.get("label", "")
        fs = self._value_size(value)
        need = 56 + 30 + round(fs * 1.1) + (54 if label else 0)
        inner = (f'<div class="idx"><i></i><b></b></div><div class="v" style="font-size:{fs}px">{self.h(value)}</div>'
                 + (f'<div class="l">{self.h(label)}</div>' if label else ""))
        self.chest_card(bid, a, b, need, inner, S, "number", value)
        self.beat(bid, "number", a, b, self.disp(value))

    def counter(self, bid, a, b, bt):
        """a number that counts up to the value the speaker says: discrete frames swapped on the timeline (seek-safe)"""
        _, S = self.pack(bt)
        target = float(bt["value"])
        disp = bt.get("display") or (str(int(target)) if target.is_integer() else str(target))
        label = bt.get("label", "")
        fs = self._value_size(disp)
        need = 56 + 30 + round(fs * 1.1) + (54 if label else 0)
        steps = int(bt.get("steps", 14))
        start = float(bt.get("start", 0))
        dur = min(1.1, max(0.4, (b - a) * 0.45))
        pre, suf = bt.get("prefix", ""), bt.get("suffix", "")
        vals = []
        for k in range(steps):
            x = start + (target - start) * (1 - (1 - (k + 1) / steps) ** 3)
            vals.append(disp if k == steps - 1 else f"{pre}{round(x) if target.is_integer() else round(x, 1)}{suf}")
        spans = "".join(f'<span class="s" id="{bid}s{k}">{self.h(v)}</span>' for k, v in enumerate(vals))
        inner = (f'<div class="idx"><i></i><b></b></div><div class="v" style="font-size:{fs}px;height:{round(fs * 1.1)}px">{spans}</div>'
                 + (f'<div class="l">{self.h(label)}</div>' if label else ""))
        self.chest_card(bid, a, b, need, inner, S, "counter", disp)
        t0 = a + 0.2
        for k in range(steps):
            self.st(f"#{bid}s{k}", {"opacity": 1}, t0 + dur * k / steps)
            if k + 1 < steps:
                self.st(f"#{bid}s{k}", {"opacity": 0}, t0 + dur * (k + 1) / steps)
        self.snd("ui", t0 + dur, f"{bid} lands", S)
        self.beat(bid, "counter", a, b, self.disp(disp), keys=[t0 + dur + 0.2])

    def compare(self, bid, a, b, bt):
        _, S = self.pack(bt)
        A, Bs = bt["a"], bt["b"]

        def side(x, cls, sid):
            items = "".join(f"<p>{self.h(t)}</p>" for t in x.get("items", []))
            k = f'<div class="k">{self.h(x["kicker"])}</div>' if x.get("kicker") else ""
            t = self.h(x["title"])
            if cls == "a1" and bt.get("strike_at") is not None:
                t = f'<span class="sk" id="{bid}x">{t}</span>'      # struck through line by line, right to left
            return f'<div class="side {cls}" id="{sid}">{k}<h4>{t}</h4>{items}</div>'
        rows = max(len(A.get("items", [])), len(Bs.get("items", [])))
        need = 90 + 70 + 66 * rows + 60
        inner = (f'<div class="idx"><i></i>{self.h(bt.get("kicker", ""))}<b></b></div>'
                 f'<div class="cmp">{side(A, "a1", bid + "a")}<div class="vs">{self.h(bt.get("vs", "در برابر"))}</div>{side(Bs, "b2", bid + "b")}</div>')
        w = self.where(bt, a, b, need)
        ta = max(a + 0.1, self.at(A["at"], what=f"{bid} a") - 0.05) if A.get("at") is not None else a + 0.15
        tb = max(ta + 0.3, self.at(Bs["at"], what=f"{bid} b") - 0.05) if Bs.get("at") is not None else ta + 0.6
        if w == "page":
            self.page_body(bid, S, inner, 520)
            b = self.page_window(bid, a, b, S, "compare", "compare")
            ta, tb = min(ta, b - 0.8), min(tb, b - 0.5)
        else:
            self.chest_card(bid, a, b, need, inner, S, "compare", A["title"])
        for sid, t in ((f"#{bid}a", ta), (f"#{bid}b", tb)):
            self.ft(sid, {"opacity": 0, "y": 16}, {"opacity": 1, "y": 0, "duration": 0.24, "ease": "power3.out"}, t)
        self.snd("ui", tb, f"{bid} second side", S)
        if bt.get("strike_at") is not None:
            tx = max(ta + 0.2, self.at(bt["strike_at"], what=f"{bid} strike"))
            self.ft(f"#{bid}x", {"backgroundSize": "0% 7px"}, {"backgroundSize": "100% 7px", "duration": 0.36, "ease": "power2.out"}, tx)
        self.beat(bid, "compare", a, b, self.disp(A["title"]) + " / " + self.disp(Bs["title"]), keys=[ta + 0.3, tb + 0.3])

    def diagram(self, bid, a, b, bt):
        """nodes appear when they are said; the arrow into a node draws itself just before it (stroke-dashoffset)"""
        _, S = self.pack(bt)
        nodes, layout = bt["nodes"], bt.get("layout", "flow")
        n = len(nodes)
        if not 2 <= n <= 6:
            raise BuildError(f"{bid}: a diagram has 2-6 nodes ({n})")
        wbox = W - self.B["grid"]["right_ui_inset"] - self.B["grid"]["margin"] - 88
        boxes, paths = [], []
        if layout == "row" and n <= 3:
            gap = 70
            nw = (wbox - gap * (n - 1)) // n
            nh = 150
            for k in range(n):                     # right to left, the reading order
                x = wbox - (k + 1) * nw - k * gap
                boxes.append((x, 0, nw, nh))
            for k in range(1, n):
                x0, x1 = boxes[k - 1][0] - 8, boxes[k][0] + boxes[k][2] + 8
                y = nh // 2
                paths.append(f"M{x0},{y} L{x1 + 12},{y} M{x1 + 30},{y - 18} L{x1 + 10},{y} L{x1 + 30},{y + 18}")
            hh = nh
        elif layout == "cycle" and n >= 3:
            import math
            R_ = 250 if n <= 4 else 290
            cx, cy = wbox // 2, R_ + 70
            nw, nh = 300, 120
            pts = [(cx + R_ * math.sin(2 * math.pi * k / n), cy - R_ * math.cos(2 * math.pi * k / n)) for k in range(n)]
            for x, y in pts:
                boxes.append((round(x - nw / 2), round(y - nh / 2), nw, nh))
            for k in range(n):
                (x0, y0), (x1, y1) = pts[k], pts[(k + 1) % n]
                mx, my = (x0 + x1) / 2 + (x0 + x1 - 2 * cx) * 0.18, (y0 + y1) / 2 + (y0 + y1 - 2 * cy) * 0.18
                f0 = (x0 + (mx - x0) * 0.42, y0 + (my - y0) * 0.42)
                f1 = (x1 + (mx - x1) * 0.42, y1 + (my - y1) * 0.42)
                paths.append(f"M{f0[0]:.0f},{f0[1]:.0f} Q{mx:.0f},{my:.0f} {f1[0]:.0f},{f1[1]:.0f}")
            hh = 2 * R_ + 140
        else:                                       # flow: top to bottom
            nh, gap = 104, 64
            nw = min(wbox, 720)
            x = (wbox - nw) // 2
            for k in range(n):
                boxes.append((x, k * (nh + gap), nw, nh))
            for k in range(1, n):
                y0, y1 = boxes[k - 1][1] + nh + 6, boxes[k][1] - 8
                cx = wbox // 2
                paths.append(f"M{cx},{y0} L{cx},{y1} M{cx - 16},{y1 - 18} L{cx},{y1} L{cx + 16},{y1 - 18}")
            hh = n * nh + (n - 1) * gap
        nd = "".join(f'<div class="node{" last" if k == n - 1 and bt.get("accent_last", True) else ""}" id="{bid}n{k}" '
                     f'style="left:{x}px;top:{y}px;width:{w_}px;height:{h_}px">{self.h(nd_["text"])}</div>'
                     for k, ((x, y, w_, h_), nd_) in enumerate(zip(boxes, nodes)))
        svg = f'<svg width="{wbox}" height="{hh}">' + "".join(f'<path id="{bid}p{k}" d="{d}" pathLength="1" stroke-dasharray="1" stroke-dashoffset="1"/>'
                                                              for k, d in enumerate(paths)) + "</svg>"
        title = f'<div class="ttl">{self.h(bt["title"])}</div>' if bt.get("title") else ""
        inner = f'<div class="idx"><i></i>{self.h(bt.get("kicker", ""))}<b></b></div>{title}<div class="dg" style="height:{hh}px">{svg}{nd}</div>'
        need = 90 + (80 if title else 0) + hh + 40
        w = self.where(bt, a, b, need)
        ts = [max(a + 0.1 + 0.12 * k, self.at(x["at"], what=f"{bid} node {k}") - 0.05) if x.get("at") is not None else a + 0.25 + 0.45 * k
              for k, x in enumerate(nodes)]
        if w == "page":
            self.page_body(bid, S, inner, max(380, (1920 - need) // 2 - 80))
            b = self.page_window(bid, a, b, S, "diagram", "diagram")
            last = b - 0.45
            ts = [min(t, last - 0.12 * (n - 1 - k)) for k, t in enumerate(ts)]
        else:
            self.chest_card(bid, a, b, need, inner, S, "diagram", bt.get("title") or nodes[0]["text"])
        for k, t in enumerate(ts):
            if k and k - 1 < len(paths):
                self.ft(f"#{bid}p{k - 1}", {"strokeDashoffset": 1}, {"strokeDashoffset": 0, "duration": 0.32, "ease": "power2.inOut"}, t - 0.28)
            self.ft(f"#{bid}n{k}", {"opacity": 0, "scale": 0.9}, {"opacity": 1, "scale": 1, "duration": 0.24, "ease": "back.out(1.6)"}, t)
            self.snd("ui", t, f"{bid} node {k + 1}", S)
        if layout == "cycle" and len(paths) == n:
            self.ft(f"#{bid}p{n - 1}", {"strokeDashoffset": 1}, {"strokeDashoffset": 0, "duration": 0.32, "ease": "power2.inOut"}, ts[-1] + 0.3)
        self.beat(bid, "diagram", a, b, self.disp(bt.get("title") or " → ".join(x["text"] for x in nodes)), keys=[t + 0.3 for t in ts])

    def chart(self, bid, a, b, bt):
        _, S = self.pack(bt)
        bars = bt["bars"]
        if not bt.get("source"):
            raise BuildError(f"{bid}: a chart needs `source` (\"spoken\" when the speaker said every value, else the citation)")
        mx = max(float(x["value"]) for x in bars) or 1
        rows = "".join(f'<div class="bar{" hi" if x.get("highlight") else ""}" id="{bid}r{k}"><div class="lb">{self.h(x["label"])}</div>'
                       f'<div class="tr"><div class="fl" id="{bid}f{k}"></div></div><div class="vl">{self.h(x.get("display") or str(x["value"]))}</div></div>'
                       for k, x in enumerate(bars))
        src = "" if bt["source"] == "spoken" else f'<div class="srcl">{html.escape(bt["source"])}</div>'
        title = f'<div class="ttl">{self.h(bt["title"])}</div>' if bt.get("title") else ""
        inner = f'<div class="idx"><i></i>{self.h(bt.get("kicker", ""))}<b></b></div>{title}<div class="ch">{rows}</div>{src}'
        need = 90 + (80 if title else 0) + 70 * len(bars) + (40 if src else 0) + 40
        w = self.where(bt, a, b, need)
        ts = [max(a + 0.1 + 0.15 * k, self.at(x["at"], what=f"{bid} bar {k}") - 0.05) if x.get("at") is not None else a + 0.3 + 0.35 * k
              for k, x in enumerate(bars)]
        if w == "page":
            self.page_body(bid, S, inner, 520)
            b = self.page_window(bid, a, b, S, "chart", "chart")
            ts = [min(t, b - 0.6) for t in ts]
        else:
            self.chest_card(bid, a, b, need, inner, S, "chart", bt.get("title") or bars[0]["label"])
        for k, (x, t) in enumerate(zip(bars, ts)):
            self.ft(f"#{bid}r{k}", {"opacity": 0}, {"opacity": 1, "duration": 0.18, "ease": "none"}, t)
            self.ft(f"#{bid}f{k}", {"scaleX": 0}, {"scaleX": max(0.02, float(x["value"]) / mx), "duration": 0.6, "ease": "power2.out"}, t + 0.05)
            self.snd("ui", t, f"{bid} bar {k + 1}", S)
        self.beat(bid, "chart", a, b, self.disp(bt.get("title") or bars[0]["label"]), keys=[t + 0.7 for t in ts])

    def code(self, bid, a, b, bt):
        _, S = self.pack(bt)
        lines = bt["lines"]
        hl = bt.get("highlight")

        def esc_line(s):
            e = html.escape(s, quote=False)
            for mark in ("//", "#"):
                if mark in e and not e.strip().startswith(("#include", "#!")):
                    i = e.index(mark)
                    return e[:i] + f'<span class="c">{e[i:]}</span>'
            return e
        body = "".join(f'<div class="ln{" hl" if hl == k else ""}" id="{bid}l{k}">{esc_line(x) or " "}</div>' for k, x in enumerate(lines))
        fn = html.escape(bt.get("file", ""))
        inner = (f'<div class="idx"><i></i>{self.h(bt.get("kicker", ""))}<b></b></div>'
                 f'<div class="win"><div class="bar"><i></i><i></i><i></i><span>{fn}</span></div><div class="code mono">{body}</div></div>')
        need = 90 + 54 + 48 * len(lines) + 70
        w = self.where(bt, a, b, need)
        if w == "page":
            self.page_body(bid, S, inner, 460)
            b = self.page_window(bid, a, b, S, "code", "code")
        else:
            self.chest_card(bid, a, b, need, inner, S, "code", fn or lines[0], sound=None)
        span = max(0.4, min(1.6, (b - a) - 0.7))
        t = a + 0.25
        total = sum(max(1, len(x)) for x in lines)
        for k, x in enumerate(lines):
            d = span * max(1, len(x)) / total
            self.ft(f"#{bid}l{k}", {"clipPath": "inset(0 100% 0 0)"}, {"clipPath": "inset(0 0% 0 0)", "duration": d,
                                                                       "ease": f"steps({max(1, len(x))})"}, t)
            t += d
        self.snd("ui", a + 0.25, f"{bid} typing", S)
        self.beat(bid, "code", a, b, fn or lines[0], keys=[a + 0.3 + span])

    def ui(self, bid, a, b, bt):
        _, S = self.pack(bt)
        app = html.escape(bt.get("app", ""))
        prm = f'<div class="pr" id="{bid}q">{self.h(bt["prompt"])}</div>' if bt.get("prompt") else ""
        lines = bt.get("lines", [])
        rs = "".join(f'<div class="rs" id="{bid}r{k}">{self.h(x)}</div>' for k, x in enumerate(lines))
        inner = (f'<div class="idx"><i></i>{self.h(bt.get("kicker", ""))}<b></b></div>'
                 f'<div class="win"><div class="bar"><i></i><i></i><i></i><span>{app}</span></div><div class="ui">{prm}{rs}</div></div>'
                 f'<div class="tagx">{self.h(bt.get("label", "نمایشی"))}</div>')
        need = 90 + 54 + (90 if prm else 0) + 60 * len(lines) + 90
        w = self.where(bt, a, b, need)
        if w == "page":
            self.page_body(bid, S, inner, 480)
            b = self.page_window(bid, a, b, S, "ui", "ui")
        else:
            self.chest_card(bid, a, b, need, inner, S, "ui", app or bt.get("prompt", ""))
        t = a + 0.2
        if prm:
            self.ft(f"#{bid}q", {"opacity": 0, "y": 14}, {"opacity": 1, "y": 0, "duration": 0.24, "ease": "power3.out"}, t)
            t += 0.5
        for k in range(len(lines)):
            at = self.at(bt["at"][k], what=f"{bid} line {k}") if bt.get("at") and k < len(bt["at"]) else t + 0.35 * k
            self.ft(f"#{bid}r{k}", {"opacity": 0, "y": 10}, {"opacity": 1, "y": 0, "duration": 0.22, "ease": "power2.out"}, min(at, b - 0.3))
        self.beat(bid, "ui", a, b, app or self.disp(bt.get("prompt", "")))

    def kinetic(self, bid, a, b, bt):
        """the speaker's own words, word by word on their spoken times: a page (full screen) or the top band"""
        _, S = self.pack(bt)
        ws = self.tok_words(bt["from"], bt["to"])
        emph = set(bt.get("emphasis", []))
        where = bt.get("where", "page")
        texts = [self.disp(t["w"]) for t in ws]
        size = int(bt.get("size") or (110 if sum(len(x) for x in texts) <= 40 else 86))
        spans = " ".join(f'<span class="{"kw" if where == "page" else "w"}{" em" if t["i"] in emph else ""}" id="{bid}w{k}">{fa.bidi_html(x)}</span>'
                         for k, (t, x) in enumerate(zip(ws, texts)))
        if where == "page":
            self.layers["page"].append(self.page_open(bid, S) + f'<div class="st" style="font-size:{size}px">{spans}</div></div>')
            b = self.page_window(bid, a, b, S, "kinetic", "kinetic")
        else:
            z = self.zones(a, b)["top"]
            need = int(size * 1.25 * (1 + sum(len(x) + 1 for x in texts) // 16))
            if z[3] < need:
                raise BuildError(f"{bid}: kinetic text needs {need}px above the head, the band has {z[3]}px (use where: page)")
            top = z[1] + (z[3] - need) // 2
            self.layers["top"].append(f'<div class="kin b" id="{bid}" style="top:{top}px;font-size:{size}px;--acc:{self.accent(S)}">{spans}</div>')
            self.st(f"#{bid}", {"opacity": 1}, max(0.0, a - 0.01))
            self.leave(f"#{bid}", b, S)
            self.guard(bid, [self.B["grid"]["right_ui_inset"], top, W - self.B["grid"]["right_ui_inset"] - self.B["grid"]["margin"], need], a, b)
            self.hide.append((a, b))
            self.windows.append((a, b, "kinetic", bid))
        m = S["motion"]
        for k, t in enumerate(ws):
            at = min(max(a + 0.05, t["s"] - 0.03), b - 0.25)
            self.ft(f"#{bid}w{k}", {"opacity": 0, "y": 24 if not m.get("punch") else 0, "scale": 1.0 if not m.get("punch") else 1.25},
                    {"opacity": 1, "y": 0, "scale": 1, "duration": 0.2, "ease": m["ease_in"]}, at)
        self.beat(bid, "kinetic", a, b, " ".join(texts))

    def quote(self, bid, a, b, bt):
        """the speaker's exact words from..to on a page, with «» (verbatim by construction: the text IS the tokens)"""
        _, S = self.pack(bt)
        ws = self.tok_words(bt["from"], bt["to"])
        texts = [self.disp(t["w"]) for t in ws]
        texts[-1] = fa.strip_punct(texts[-1])
        size = 96 if sum(len(x) for x in texts) <= 42 else 78
        words = " ".join(f'<span class="w" id="{bid}w{k}">{fa.bidi_html(x)}</span>' for k, x in enumerate(texts))
        k_ = f'<div class="ft">{self.h(bt.get("kicker", ""))}</div>' if bt.get("kicker") else ""
        self.layers["page"].append(self.page_open(bid, S) + f'<div class="ql">«</div><div class="st" id="{bid}s" style="top:560px;font-size:{size}px">{words}</div>{k_}</div>')
        b = self.page_window(bid, a, b, S, "quote", "quote")
        span = max(0.3, (b - a) - 0.9)
        for k in range(len(texts)):
            self.ft(f"#{bid}w{k}", {"opacity": 0, "y": 30}, {"opacity": 1, "y": 0, "duration": 0.36, "ease": "power3.out"}, a + 0.2 + span * k / max(1, len(texts)))
        self.beat(bid, "quote", a, b, " ".join(texts))

    def statement(self, bid, a, b, bt):
        _, S = self.pack(bt)
        text, kicker = bt["text"], bt.get("kicker", "")
        ws = self.disp(text).split()
        words = " ".join(f'<span class="w" id="{bid}w{k}">{fa.bidi_html(w)}</span>' for k, w in enumerate(ws))
        self.n += 1
        no = fa.persian_digits(f"{self.n:02d}")
        q = '<div class="qm">؟</div>' if bt.get("variant") == "question" else ""
        self.layers["page"].append(self.page_open(bid, S) + f'{q}<div class="no">{no}</div>'
                                   f'<div class="rl" id="{bid}r"></div><div class="st" id="{bid}s">{words}</div>'
                                   + (f'<div class="ft">{self.h(kicker)}</div>' if kicker else "") + "</div>")
        b = self.page_window(bid, a, b, S, self.disp(text), "statement")
        self.ft(f"#{bid}r", {"scaleX": 0}, {"scaleX": 1, "duration": 0.45, "ease": "power2.out"}, a + 0.12)
        span = max(0.3, (b - a) - 0.9)
        for k in range(len(ws)):
            self.ft(f"#{bid}w{k}", {"opacity": 0, "y": 40, "filter": "blur(8px)"},
                    {"opacity": 1, "y": 0, "filter": "blur(0px)", "duration": 0.42, "ease": "power3.out"},
                    a + 0.2 + span * k / max(1, len(ws)))
        self.tween(f"#{bid}s", {"scale": 1}, {"scale": 1.07, "duration": b - a, "ease": "none"}, a)
        self.beat(bid, "statement", a, b, self.disp(text))

    def broll(self, bid, a, b, bt, reel_dir):
        _, S = self.pack(bt)
        for k in ("src", "source", "license"):
            if not bt.get(k):
                raise BuildError(f"{bid}: B-roll needs `{k}` (every external asset carries its source and licence)")
        src = os.path.join(reel_dir, bt["src"])
        if not os.path.exists(src):
            raise BuildError(f"{bid}: {src} not found")
        os.makedirs(os.path.join(self.P, "assets", "broll"), exist_ok=True)
        dst = os.path.join("assets", "broll", os.path.basename(src))
        shutil.copy(src, os.path.join(self.P, dst))
        where = bt.get("where", "chest")
        z = self.zones(a, b)[where]
        wd = min(760, z[2])
        hh = min(z[3] - 20, int(wd * 0.62))
        if hh < 260:
            raise BuildError(f"{bid}: no room for a B-roll frame in the {where} band over {a:.2f}-{b:.2f} s")
        x, y = (W - wd) // 2 - 30, z[1] + (z[3] - hh) // 2
        video = os.path.splitext(src)[1].lower() in (".mp4", ".mov", ".webm", ".m4v")
        media = (f'<video id="{bid}v" src="{dst}" data-start="{a:.3f}" data-duration="{b - a:.3f}" data-track-index="{5 + self.n}" '
                 f'data-media-start="{bt.get("in", 0)}" muted playsinline></video>') if video else f'<img src="{dst}">'
        self.n += 1
        credit = f'<div class="src">{html.escape(bt.get("credit", ""))}</div>' if bt.get("credit") else ""
        self.layers["chest" if where == "chest" else "top"].append(
            f'<div class="broll" id="{bid}" style="left:{x}px;top:{y}px;width:{wd}px;height:{hh}px">{media}{credit}</div>')
        self.ft(f"#{bid}", {"opacity": 0, "y": 30, "scale": 0.96}, {"opacity": 1, "y": 0, "scale": 1, "duration": 0.28, "ease": "power3.out"}, a)
        self.leave(f"#{bid}", b, S)
        if where == "chest":
            self.hide.append((a - 0.05, b))
        self.insert(bid, dst, a, b, self.said(a, b), "card", bt.get("kind", "stock"))
        self.guard(bid, [x, y, wd, hh], a, b)
        self.snd("card", a, f"{bid} b-roll", S)
        self.windows.append((a, b, "broll", bid))
        self.beat(bid, "broll", a, b, bt.get("line") or os.path.basename(src))

    # ---------------------------------------------------------------- joins between segments
    def joins(self):
        """the edit times where two segments that are NOT continuous in the source meet, with the plan's join style.
        flash: a short paper flash; cover: a component must span the join; punch / cut: nothing here (punch is a
        framing change made in the cut)."""
        pieces = self.edl.get("pieces", [])
        styles_ = {j.get("after"): j for j in self.plan.get("joins", [])}
        segs = self.plan.get("segments", [])
        seg_of = {}
        for k, (w0, w1) in enumerate(segs):
            for p in pieces:
                if w0 <= p["w0"] <= w1:
                    seg_of.setdefault(k, []).append(p)
        out = []
        for k in range(1, len(segs)):
            if k not in seg_of or (k - 1) not in seg_of:
                continue
            prev, nxt = seg_of[k - 1][-1], seg_of[k][0]
            contiguous = nxt["w0"] == prev["w1"] + 1 and abs(nxt["a"] - prev["b"]) < 0.05
            if contiguous:
                continue
            t = nxt["start"]
            j = styles_.get(k - 1, {})
            style = j.get("style", "punch")
            out.append({"after": k - 1, "t": r3(t), "style": style, "source_from": prev["b"], "source_to": nxt["a"]})
            if style == "flash":
                fid = f"join{k}"
                self.layers["fx"].append(f'<div class="flash" id="{fid}"></div>')
                self.ft(f"#{fid}", {"opacity": 0}, {"opacity": 0.85, "duration": 0.06, "ease": "none"}, t - 0.06)
                self.tween(f"#{fid}", {"opacity": 0.85}, {"opacity": 0, "duration": 0.16, "ease": "power2.out"}, t)
                self.snd("join", t - 0.04, f"join {k}")
            elif style == "cover":
                if not any(a <= t - 0.1 and b >= t + 0.1 for a, b, *_ in self.windows):
                    raise BuildError(f"join after segment {k - 1} at {t:.2f} s is set to `cover` but no component spans it "
                                     "(add a page / chest beat whose from..to crosses the join)")
        return out

    # ---------------------------------------------------------------- captions
    def caption_cards(self):
        """caption cards from the display tokens. A word that starts while a graphic hides the captions is not put on a
        card at all (the graphic carries that moment) and it splits the card around it, so a card never holds a word it
        cannot show; card windows are then clamped to the free time."""
        C, cap = self.B["captions"], self.plan.get("captions", {})
        breaks, emph = set(cap.get("breaks", [])), set(cap.get("emphasis", []))
        off = [(self.at(x, what="captions.hide"), self.at(y, True, what="captions.hide")) for x, y in cap.get("hide", [])]
        blocks = sorted(self.hide + off)
        join_t = [j["t"] for j in getattr(self, "_joins", [])]

        def blocked(t):
            return any(x - 0.02 <= t["s"] < y for x, y in blocks)
        cards, cur = [], []
        for t in self.toks:
            if blocked(t):
                if cur:
                    cards.append(cur)
                    cur = []
                continue
            if cur:
                gap = t["s"] - cur[-1]["e"]
                chars = sum(len(x["w"]) + 1 for x in cur) + len(t["w"])
                at_join = any(cur[-1]["e"] - 0.02 <= jt <= t["s"] + 0.02 for jt in join_t)
                if (len(cur) >= C["max_words"] or chars > C["max_chars"] or gap > C["gap_break"] or (t["i"] in breaks and t.get("sub", 0) == 0)
                        or fa.END_PUNCT.search(cur[-1]["w"]) or at_join):
                    cards.append(cur)
                    cur = []
            cur.append(t)
        if cur:
            cards.append(cur)
        for k in range(len(cards) - 1):
            while len(cards[k]) > 1 and fa.strip_punct(cards[k][-1]["w"]) in fa.FUNCTION_WORDS and len(cards[k + 1]) < C["max_words"] \
                    and cards[k + 1][0]["s"] - cards[k][-1]["e"] < C["gap_break"] and not any(cards[k][-1]["e"] <= x <= cards[k + 1][0]["s"] for x, _ in blocks):
                cards[k + 1].insert(0, cards[k].pop())
        res = []
        for k, c in enumerate(cards):
            a = c[0]["s"] - 0.06
            nxt = cards[k + 1][0]["s"] - 0.06 if k + 1 < len(cards) else self.TV
            b = min(nxt, c[-1]["e"] + C["hold_max"])
            for x, y in blocks:                      # end before the next graphic, start after the one before
                if a < x < b:
                    b = x
                if x <= a < y:
                    a = y
            if res and a < res[-1][1]:
                a = res[-1][1]
            res.append((a, b, c))
        return [(a, b, c) for a, b, c in res if b - a >= 0.2], emph

    def captions(self):
        """karaoke captions: the phrase stays on screen and in place; the word being said is lit in the accent at ITS
        OWN start time (Whisper word times, remapped through the cut), the words still to come are dimmed, said words are
        white, emphasis words keep the accent. `fill` sweeps the accent through the word in reading direction (right to
        left for Persian, left to right inside an English island); `color` changes colour. Neither changes layout."""
        C, T = self.B["captions"], self.B["type"]
        cfg = self.plan.get("captions", {})
        mode = cfg.get("mode") or self.S["caption"]["mode"]
        karaoke = cfg.get("karaoke", True)
        up = self.S["caption"].get("upcoming", 0.62)
        acc = self.accent()
        cards, emph = self.caption_cards()
        line_h = int(T["caption_size"] * 1.42)
        box_h = 2 * line_h + 16
        M, MR = self.B["grid"]["margin"], self.B["grid"]["right_ui_inset"]
        self.caps = []
        nest = 0
        for k, (a, b, c) in enumerate(cards):
            fb = self.face_box(a, b)
            top = max(C["min_top"], int(fb[3]) + 40)
            floor = max([y for x0, x1, y in self.capfloor if x0 < b and x1 > a] or [0])
            if floor:
                top = max(top, min(floor, C["max_bottom"] + 10 - box_h))
            if top + box_h > C["max_bottom"] + 10 and not floor:
                z = self.zones(a, b)["top"]
                top = (z[1] + max(0, (z[3] - box_h) // 2)) if z[3] >= box_h else C["max_bottom"] - box_h
            words = [self.disp(t["w"]) for t in c]
            words = [w.strip("،.؟?!,") if i == len(words) - 1 else w for i, w in enumerate(words)]
            cid = f"c{k}"
            ids = [f"{cid}w{j}" for j in range(len(c))]
            text = fa.tokens_html(words, [t["i"] in emph for t in c], word_ids=ids if karaoke else None)
            box = " box" if C.get("box") else ""
            self.layers["caps"].append(f'<div class="cap b{box} k-{mode}" id="{cid}" dir="rtl" style="top:{top}px;--acc:{acc};--up:{up if karaoke else 1}">'
                                       f'<span class="ct">{text}</span></div>')
            m = self.S["motion"]
            self.ft(f"#{cid}", {"opacity": 0, "y": 12},
                    {"opacity": 1, "y": 0, "duration": min(m["in"], max(0.08, b - a - 0.1)), "ease": m["ease_in"]}, a)
            self.tween(f"#{cid}", {"opacity": 1}, {"opacity": 0, "duration": 0.1, "ease": "none"}, max(a + 0.12, b - 0.1))
            if karaoke:
                for j, t in enumerate(c):
                    s = max(a, t["s"] - 0.02)
                    e = c[j + 1]["s"] - 0.02 if j + 1 < len(c) else min(b, t["e"] + 0.15)
                    e = max(s + 0.06, e)
                    ltr = fa.has_latin(words[j]) and not fa.has_persian(words[j])
                    f = f"#{ids[j]}f"
                    if mode == "fill":
                        self.ft(f, {"width": "0%", "opacity": 1}, {"width": "100%", "duration": max(0.06, min(0.9, t["e"] - t["s"])),
                                                                  "ease": "none"}, s)
                        if t["i"] not in emph:
                            self.tween(f, {"opacity": 1}, {"opacity": 0, "duration": 0.12, "ease": "power1.out"}, e)
                    else:
                        self.ft(f, {"opacity": 0}, {"opacity": 1, "duration": 0.08, "ease": "power1.out"}, s)
                        if t["i"] not in emph:
                            self.tween(f, {"opacity": 1}, {"opacity": 0, "duration": 0.14, "ease": "power1.out"}, e)
                    self.ft(f"#{ids[j]}", {"color": f"rgba(255,255,255,{up})"}, {"color": "rgba(255,255,255,1)", "duration": 0.08, "ease": "none"}, s)
                    nest += 1
            self.guard(f"caption {k}", [M, top, W - M - MR, box_h], a + 0.05, b - 0.05)
            self.caps.append({"id": cid, "a": r3(a), "b": r3(b), "text": " ".join(words), "w0": c[0]["i"], "w1": c[-1]["i"], "top": top,
                              "mode": mode if karaoke else "static",
                              "words": [{"id": ids[j], "w": words[j], "i": t["i"], "s": r3(t["s"]), "e": r3(t["e"]), "est": bool(t.get("est"))}
                                        for j, t in enumerate(c)]})
        return self.caps

    # ---------------------------------------------------------------- build
    def build(self, reel_dir):
        dispatch = {"hook": self.hook, "term": self.term, "list": self.listing, "number": self.number, "counter": self.counter,
                    "compare": self.compare, "diagram": self.diagram, "chart": self.chart, "code": self.code, "ui": self.ui,
                    "kinetic": self.kinetic, "quote": self.quote, "statement": self.statement}
        for k, bt in enumerate(self.plan.get("beats", [])):
            kind = bt.get("type")
            if kind not in SEC:
                raise BuildError(f"beat {k}: unknown type {kind!r} (one of {sorted(SEC)})")
            bid = bt.get("id") or f"{kind}{k}"
            a = self.at(bt["from"], what=bid) - 0.04
            b = self.at(bt["to"], True, what=bid) + float(bt.get("hold", 0.35))
            b = min(b, self.TV)
            if kind == "hook":
                a = max(0.0, a)
            if kind == "broll":
                self.broll(bid, a, b, bt, reel_dir)
            else:
                dispatch[kind](bid, a, b, bt)
        if len(self.used) > 2:
            raise BuildError(f"{len(self.used)} style packs in one reel ({', '.join(sorted(self.used))}): at most a base and one mix-in")
        self._joins = self.joins()
        caps = self.captions()
        mus = self.B["sound"].get("music")
        if mus:
            self.music = {"id": mus, "db": -24, "duck": -6}
        audio = self._audio()
        plate = self.held_plate()
        body = (f'<div id="cam"><video id="vplate" src="{plate}" data-start="0" data-duration="{self.T}" data-track-index="0" muted playsinline></video></div>\n'
                + "\n".join(self.layers["caps"] + self.layers["top"] + self.layers["chest"] + self.layers["page"] + self.layers["fx"] + audio))
        c = self.B["colors"]
        css = font_faces(self.B, self.P) + CSS
        for k_, v in {"%FAM%": self.B["type"]["family"], "%PAPER%": c["paper"], "%INK%": c["ink"],
                      "%LAT%": str(self.B["type"]["latin_scale"]), "%CS%": str(self.B["type"]["caption_size"]),
                      "%CW%": str(self.B["type"]["caption_weight"]), "%ML%": str(self.B["grid"]["margin"]),
                      "%MR%": str(self.B["grid"]["right_ui_inset"])}.items():
            css = css.replace(k_, v)
        self.write_page(css, body, [], lang="fa")
        cov = sum(min(b, self.TV) - a for a, b in self.hide) / max(1, self.TV)
        extra = {"style": self.style_id, "styles_used": sorted(self.used), "graphics_cover_pct": round(100 * cov, 1), "captions": caps,
                 "joins": self._joins, "shots": load_json(os.path.join(self.P, "build", "edl_map.json")).get("shots", []),
                 "est_words": sum(1 for t in self.toks if t.get("est"))}
        if cov > 0.35:
            self.notes.append(f"WARN graphics hide the captions {100 * cov:.0f} % of the reel (> 35 %): restraint")
        return self.finish("reel-factory", extra)


def build(P, rid):
    R = P.reel_dir(rid, "project")
    plan = load_json(P.reel_dir(rid, "plan.json"))
    from .reels import display_tokens
    toks = display_tokens(load_json(os.path.join(R, "build", "tokens.edit.json")), plan)
    edl = load_json(os.path.join(R, "build", "edl_map.json"), {})
    r = PersianReel(R, plan, toks, P.meta["fps"], edl)
    m = r.build(P.reel_dir(rid))
    import subprocess
    from .common import media_env
    lint = subprocess.run([os.path.join(G, "scripts", "hf.sh"), "lint"], cwd=R, env=media_env(), capture_output=True, text=True)
    print((lint.stdout + lint.stderr).strip()[-1500:])
    if lint.returncode != 0:
        raise SystemExit(f"hyperframes lint failed for {rid}")
    from .subcheck import check_build
    check_build(P, rid)
    return m
