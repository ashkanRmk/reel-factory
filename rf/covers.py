"""Covers: 1080x1920, faceless, Estedad, RTL, one dominant visual concept per cover, many compositions (not one).
plan.json "cover":
  {"template": "<one of TEMPLATES>", "title": "...", "kicker": "...", "accent": "#hex (optional)", "bg": "paper|ink|navy|accent",
   "visual": {...template specific...}}
`*word*` in the title marks the word in the accent colour.

templates and their `visual`:
  poster     a large icon as the visual anchor + the title          {"icon": "<ICONS name>"}
  metaphor   an oversized icon cropped by the frame edge (a mood)   {"icon": "..."}
  question   the title as a question over a giant ؟                {}
  versus     two sides with a divider                               {"a": "...", "b": "...", "a_icon": "...", "b_icon": "..."}
  strike     an old belief crossed out above the new idea           {"strike": "the old belief"}
  number     a giant figure the speaker says                        {"number": "۲ روز", "label": "..."}
  diagram    a small flow: 2-4 nodes and arrows                     {"nodes": ["...", "..."]}
  terminal   an editor / terminal window with 1-4 lines             {"lines": ["$ ..."], "file": "..."}
  photo      a licensed image as the visual (framed, not graded)    {"image": "path under the reel dir", "source", "license"}
  type       typography is the concept: a huge accent word          {"word": "..."}
Every important element sits inside the profile-grid crop (centre 1080x1440, y 240-1680) and clear of the Reels UI.
The icons are drawn here (simple strokes, original), so they carry no licence."""
from __future__ import annotations

import base64
import html
import mimetypes
import os
import re

from . import persian as fa
from .common import ROOT, brand

TEMPLATES = ("poster", "metaphor", "question", "versus", "strike", "number", "diagram", "terminal", "photo", "type")

# 48-unit viewBox, stroke icons (stroke = currentColor, width set by CSS)
ICONS = {
    "code": '<path d="M17 14 7 24l10 10M31 14l10 10-10 10M27 10l-6 28"/>',
    "terminal": '<rect x="5" y="9" width="38" height="30" rx="4"/><path d="m13 19 6 5-6 5M23 31h11"/>',
    "chip": '<rect x="13" y="13" width="22" height="22" rx="3"/><rect x="19" y="19" width="10" height="10"/><path d="M19 6v7M29 6v7M19 35v7M29 35v7M6 19h7M6 29h7M35 19h7M35 29h7"/>',
    "brain": '<path d="M24 9c-3-4-11-3-11 4-5 1-6 8-2 10-3 4 0 10 5 9 1 5 8 6 8 1V9Zm0 0c3-4 11-3 11 4 5 1 6 8 2 10 3 4 0 10-5 9-1 5-8 6-8 1"/><path d="M18 19c2 0 3 2 3 4M30 19c-2 0-3 2-3 4M18 30c2-1 4-1 6 1M30 30c-2-1-4-1-6 1"/>',
    "robot": '<rect x="10" y="15" width="28" height="22" rx="6"/><path d="M24 15V8M21 8h6"/><circle cx="18" cy="25" r="2.5"/><circle cx="30" cy="25" r="2.5"/><path d="M19 32h10M6 23v6M42 23v6"/>',
    "camera": '<path d="M7 16h7l3-5h14l3 5h7v21H7z"/><circle cx="24" cy="26" r="7"/>',
    "gear": '<circle cx="24" cy="24" r="6"/><path d="M24 5v6M24 37v6M5 24h6M37 24h6M10.6 10.6l4.2 4.2M33.2 33.2l4.2 4.2M10.6 37.4l4.2-4.2M33.2 14.8l4.2-4.2"/><circle cx="24" cy="24" r="13"/>',
    "flame": '<path d="M24 42c-8 0-13-6-12-13 1-6 6-9 6-16 5 3 7 7 7 11 2-1 3-4 3-6 5 4 8 9 8 13 0 6-5 11-12 11Z"/><path d="M24 42c-3 0-5-2-5-5 0-4 5-6 5-10 3 3 5 6 5 10 0 3-2 5-5 5Z"/>',
    "bolt": '<path d="M27 5 11 27h12l-3 16 17-23H25z"/>',
    "clock": '<circle cx="24" cy="24" r="18"/><path d="M24 13v12l8 5"/>',
    "hourglass": '<path d="M13 6h22M13 42h22M15 6c0 10 18 12 18 18S15 32 15 42M33 6c0 10-18 12-18 18s18 8 18 18"/>',
    "chart-up": '<path d="M7 41h34M7 7v34"/><path d="m12 32 9-9 6 5 12-14"/><path d="M32 14h7v7"/>',
    "chart-down": '<path d="M7 41h34M7 7v34"/><path d="m12 14 9 9 6-5 12 14"/><path d="M32 32h7v-7"/>',
    "layers": '<path d="M24 7 5 17l19 10 19-10z"/><path d="m5 25 19 10 19-10M5 33l19 10 19-10"/>',
    "compass": '<circle cx="24" cy="24" r="18"/><path d="m31 17-4 10-10 4 4-10z"/>',
    "key": '<circle cx="15" cy="30" r="8"/><path d="m21 24 17-17M32 13l5 5M28 17l4 4"/>',
    "lock": '<rect x="10" y="21" width="28" height="21" rx="3"/><path d="M16 21v-6a8 8 0 0 1 16 0v6M24 29v6"/>',
    "bug": '<rect x="15" y="14" width="18" height="26" rx="9"/><path d="M15 24H7M41 24h-8M15 33H8M40 33h-7M16 17l-6-6M32 17l6-6M24 14v26M19 14a5 5 0 0 1 10 0"/>',
    "rocket": '<path d="M24 5c8 6 10 15 7 24H17c-3-9-1-18 7-24Z"/><circle cx="24" cy="18" r="3"/><path d="M17 29l-6 6 7 1M31 29l6 6-7 1M21 36l3 7 3-7"/>',
    "target": '<circle cx="24" cy="24" r="18"/><circle cx="24" cy="24" r="11"/><circle cx="24" cy="24" r="4"/><path d="M24 24 40 8M34 8h6v6"/>',
    "puzzle": '<path d="M9 17h9a4 4 0 1 1 8 0h9v9a4 4 0 1 0 0 8v8H26a4 4 0 1 0-8 0H9V31a4 4 0 1 0 0-8z"/>',
    "eye": '<path d="M4 24s7-12 20-12 20 12 20 12-7 12-20 12S4 24 4 24Z"/><circle cx="24" cy="24" r="6"/>',
    "heart": '<path d="M24 40S7 30 7 18a8.5 8.5 0 0 1 17-3 8.5 8.5 0 0 1 17 3c0 12-17 22-17 22Z"/>',
    "mountain": '<path d="m4 40 14-22 8 12 5-7 13 17z"/><path d="m18 18 3 5M31 23l2 3"/>',
    "stairs": '<path d="M6 40h9v-8h9v-8h9v-8h9V8"/><path d="m33 8 9 0"/>',
    "keyboard": '<rect x="4" y="13" width="40" height="22" rx="3"/><path d="M10 20h2M16 20h2M22 20h2M28 20h2M34 20h4M10 26h2M16 26h16M36 26h2M13 31h22"/>',
    "cloud": '<path d="M14 36h21a8 8 0 0 0 1-16 11 11 0 0 0-21-2 9 9 0 0 0-1 18Z"/>',
    "server": '<rect x="8" y="7" width="32" height="12" rx="2"/><rect x="8" y="23" width="32" height="12" rx="2"/><path d="M14 13h1M14 29h1M24 35v6M14 41h20"/>',
    "user": '<circle cx="24" cy="16" r="8"/><path d="M9 41c1-9 7-14 15-14s14 5 15 14"/>',
    "users": '<circle cx="18" cy="17" r="7"/><path d="M5 40c1-8 6-12 13-12s12 4 13 12"/><path d="M30 10a7 7 0 0 1 0 14M35 28c5 1 8 5 8 12"/>',
    "bulb": '<path d="M17 31c-4-3-6-7-6-11a13 13 0 0 1 26 0c0 4-2 8-6 11v5H17z"/><path d="M18 41h12M24 21v10"/>',
    "swap": '<path d="M8 16h30M31 9l7 7-7 7M40 32H10M17 25l-7 7 7 7"/>',
    "trophy": '<path d="M15 7h18v10a9 9 0 0 1-18 0z"/><path d="M15 11H8c0 6 3 9 8 9M33 11h7c0 6-3 9-8 9M24 26v8M16 41h16M19 34h10v7H19z"/>',
    "cursor": '<path d="m10 6 26 15-11 3-5 11z"/><path d="m25 24 9 12"/>',
    "check": '<circle cx="24" cy="24" r="18"/><path d="m16 24 6 6 11-12"/>',
    "cross": '<circle cx="24" cy="24" r="18"/><path d="m17 17 14 14M31 17 17 31"/>',
    "question": '<circle cx="24" cy="24" r="18"/><path d="M19 19a5 5 0 1 1 7 4.6c-1.4.7-2 1.8-2 3.4M24 33v1"/>',
    "infinity": '<path d="M24 24c-4-5-7-8-11-8a8 8 0 0 0 0 16c4 0 7-3 11-8s7-8 11-8a8 8 0 0 1 0 16c-4 0-7-3-11-8Z"/>',
    "mask": '<path d="M8 12c10 4 22 4 32 0v12c0 10-7 16-16 16S8 34 8 24z"/><path d="M15 22c2-2 5-2 7 0M26 22c2-2 5-2 7 0M19 31c3 2 7 2 10 0"/>',
    "ladder": '<path d="M15 4v40M33 4v40M15 12h18M15 22h18M15 32h18M15 42h18"/>',
    "seed": '<path d="M24 42V24M24 24c0-8-6-13-15-13 0 8 6 13 15 13Zm0-4c0-7 5-12 14-12 0 7-5 12-14 12Z"/>',
}

BG = {"paper": ("#F3F0EA", "#0A0A0B", "rgba(10,10,11,.5)", "rgba(10,10,11,.045)"),
      "ink": ("#0A0A0B", "#F3F0EA", "rgba(243,240,234,.55)", "rgba(243,240,234,.06)"),
      "navy": ("#14213D", "#F3F0EA", "rgba(243,240,234,.6)", "rgba(243,240,234,.07)"),
      "accent": ("%ACC%", "#0A0A0B", "rgba(10,10,11,.6)", "rgba(10,10,11,.07)")}


def icon(name, cls="ic"):
    if name not in ICONS:
        raise SystemExit(f"cover icon {name!r} is not in rf/covers.py ICONS ({', '.join(sorted(ICONS))})")
    return f'<svg class="{cls}" viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'


def title_html(t):
    """plan title -> HTML; *word* is the accent word"""
    t = fa.normalize_text(t)
    parts = re.split(r"(\*[^*]+\*)", t)
    out = []
    for p in parts:
        if p.startswith("*") and p.endswith("*"):
            out.append(f'<span class="em">{fa.bidi_html(p[1:-1])}</span>')
        else:
            out.append(fa.bidi_html(p))
    return "".join(out)


def img_data(path):
    mt = mimetypes.guess_type(path)[0] or "image/jpeg"
    return f"data:{mt};base64," + base64.b64encode(open(path, "rb").read()).decode()


CSS = """
html, body { margin: 0; overflow: hidden; }
.clip { position: absolute; inset: 0; overflow: hidden; }
body { width: 1080px; height: 1920px; overflow: hidden; background: var(--bg); color: var(--ink); font-family: "Brand", sans-serif;
       letter-spacing: 0; text-rendering: optimizeLegibility; position: relative; direction: rtl; }
.grain { position: absolute; inset: 0; background-image: linear-gradient(to left, var(--hair) 2px, transparent 2px);
         background-size: 150px 100%; background-position: right 90px top 0; }
.top { position: absolute; right: 90px; left: 90px; top: 290px; display: flex; align-items: center; gap: 18px; font-size: 32px; font-weight: 500; }
.top i { width: 20px; height: 20px; background: var(--acc); display: inline-block; }
.top .k { flex: 1; } .top .no { font-weight: 800; direction: ltr; }
.rule { position: absolute; right: 90px; left: 90px; top: 360px; height: 4px; background: var(--ink); }
.foot { position: absolute; right: 90px; left: 90px; bottom: 290px; display: flex; justify-content: space-between; font-size: 28px;
        font-weight: 500; color: var(--mute); }
.foot .h { direction: ltr; }
#t { font-weight: 800; line-height: 1.22; margin: 0; text-wrap: balance; text-align: right; }
#t .lt { font-weight: 700; font-size: .9em; }
#t .em, .em { color: var(--acc); }
.box { position: absolute; right: 90px; left: 110px; display: flex; }
.ic { stroke-width: 2.2; }
/* poster: the icon is the anchor, title below */
.poster .vis { position: absolute; right: 90px; top: 430px; width: 420px; height: 420px; color: var(--acc); }
.poster .vis .ic { width: 100%; height: 100%; stroke-width: 2.6; }
.poster .dot { position: absolute; left: 90px; top: 470px; width: 300px; height: 300px; border-radius: 50%; background: var(--hair2); }
.poster .box { top: 900px; height: 640px; align-items: flex-start; }
/* metaphor: oversized icon cut by the frame */
.metaphor .vis { position: absolute; left: -260px; top: 360px; width: 1100px; height: 1100px; color: var(--hair3); }
.metaphor .vis .ic { width: 100%; height: 100%; stroke-width: 1.4; }
.metaphor .box { top: 520px; height: 1000px; align-items: center; }
/* question */
.question .qm { position: absolute; left: 70px; top: 900px; font-size: 820px; line-height: .9; font-weight: 800; color: var(--acc); }
.question .box { top: 450px; height: 560px; align-items: flex-start; z-index: 2; }
/* versus */
.versus .halves { position: absolute; right: 90px; left: 90px; top: 430px; height: 520px; display: flex; gap: 0; }
.versus .h { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 26px; font-size: 54px;
             font-weight: 800; text-align: center; line-height: 1.25; padding: 0 20px; }
.versus .h .ic { width: 190px; height: 190px; }
.versus .h.a { color: var(--mute); }
.versus .h.b { color: var(--acc); }
.versus .mid { width: 4px; background: var(--ink); position: relative; }
.versus .mid b { position: absolute; top: 50%; left: 50%; transform: translate(-50%,-50%); background: var(--bg); padding: 16px 6px;
                 font-size: 34px; font-weight: 800; white-space: nowrap; }
.versus .box { top: 1020px; height: 560px; align-items: flex-start; }
/* strike */
.strike .old { position: absolute; right: 90px; left: 90px; top: 450px; font-size: 64px; font-weight: 700; color: var(--mute); line-height: 1.35; }
.strike .old s { text-decoration: none; position: relative; }
.strike .old s::after { content: ""; position: absolute; right: -10px; left: -10px; top: 52%; height: 9px; background: var(--acc); transform: rotate(-2deg); }
.strike .box { top: 720px; height: 860px; align-items: flex-start; }
/* number */
.number .num { position: absolute; right: 90px; left: 90px; top: 420px; font-size: 330px; font-weight: 800; line-height: 1.05; color: var(--acc); white-space: nowrap; }
.number .lbl { position: absolute; right: 96px; top: 800px; font-size: 44px; font-weight: 500; color: var(--mute); }
.number .box { top: 930px; height: 650px; align-items: flex-start; }
/* diagram */
.diagram .dg { position: absolute; right: 90px; left: 90px; top: 440px; height: 440px; display: flex; align-items: center; justify-content: space-between; }
.diagram .nd { border: 5px solid var(--ink); border-radius: 22px; padding: 24px 26px; font-size: 44px; font-weight: 800; text-align: center;
               max-width: 260px; line-height: 1.25; background: var(--bg); }
.diagram .nd.last { background: var(--acc); border-color: var(--acc); color: var(--onacc); }
.diagram .ar { flex: 1; height: 5px; background: var(--ink); position: relative; margin: 0 10px; min-width: 40px; }
.diagram .ar::after { content: ""; position: absolute; left: -4px; top: -11px; border: 13px solid transparent; border-right: 20px solid var(--ink); border-left: 0; }
.diagram .box { top: 960px; height: 620px; align-items: flex-start; }
/* terminal */
.terminal .win { position: absolute; right: 90px; left: 90px; top: 430px; border-radius: 24px; overflow: hidden; background: #0F1115;
                 box-shadow: 0 30px 80px rgba(0,0,0,.25); direction: ltr; }
.terminal .bar { height: 64px; background: #1A1D23; display: flex; align-items: center; gap: 14px; padding: 0 26px; }
.terminal .bar i { width: 18px; height: 18px; border-radius: 50%; background: #3A3F48; display: inline-block; }
.terminal .bar span { margin-left: 14px; color: #9AA0A6; font: 500 26px "Mono", Menlo, monospace; }
.terminal pre { margin: 0; padding: 30px 34px 36px; color: #E6E6E6; font: 500 38px/1.5 "Mono", Menlo, monospace; white-space: pre-wrap; }
.terminal pre b { color: var(--acc); font-weight: 600; }
.terminal .box { top: 900px; height: 680px; align-items: flex-start; }
/* photo */
.photo .ph { position: absolute; right: 90px; left: 90px; top: 420px; height: 560px; border-radius: 26px; overflow: hidden; background: #111; }
.photo .ph img { width: 100%; height: 100%; object-fit: cover; display: block; }
.photo .cr { position: absolute; left: 100px; top: 995px; font-size: 20px; color: var(--mute); direction: ltr; }
.photo .box { top: 1040px; height: 540px; align-items: flex-start; }
/* type */
.type .big { position: absolute; right: 70px; left: 40px; top: 380px; font-size: 300px; font-weight: 800; line-height: 1.05; color: var(--acc); text-align: right; white-space: nowrap; }
.type .box { top: 760px; height: 820px; align-items: flex-start; }
"""

FIT = """
window.fit = function (start, maxLines) {
  const t = document.getElementById("t"), box = document.querySelector(".box");
  let s = start;
  const lines = () => Math.round(t.getBoundingClientRect().height / (s * 1.22));
  t.style.fontSize = s + "px";
  while ((t.scrollHeight > box.clientHeight || lines() > maxLines || t.scrollWidth > box.clientWidth) && s > 60) { s -= 4; t.style.fontSize = s + "px"; }
  const r = t.getBoundingClientRect();
  document.querySelectorAll('.num, .big').forEach(e => {
    let f = parseFloat(getComputedStyle(e).fontSize);
    while (e.scrollWidth > e.clientWidth + 2 && f > 90) { f -= 6; e.style.fontSize = f + "px"; }
  });
  const big = [...document.querySelectorAll('.num, .big')].map(e => ({w: e.scrollWidth, cw: e.clientWidth}));
  return { size: s, lines: lines(), overflow: t.scrollHeight > box.clientHeight || t.scrollWidth > box.clientWidth,
           top: r.top, bottom: r.bottom, visual_overflow: big.some(x => x.w > x.cw + 2) };
};
"""


def fit_args(template):
    return {"poster": (132, 4), "metaphor": (150, 4), "question": (140, 4), "versus": (120, 3), "strike": (140, 4),
            "number": (124, 3), "diagram": (120, 3), "terminal": (120, 3), "photo": (116, 3), "type": (110, 4)}[template]


def build_html(cover, no="", foot="", handle="", fonts_css="", reel_dir="."):
    B = brand()
    tpl = cover.get("template") or "poster"
    if tpl not in TEMPLATES:
        raise SystemExit(f"cover.template {tpl!r}: one of {', '.join(TEMPLATES)}")
    acc = cover.get("accent") or B["cover"]["accent"]
    bg, ink, mute, hair = BG[cover.get("bg") or ("ink" if tpl in ("metaphor", "terminal") else "paper")]
    bg = bg.replace("%ACC%", acc)
    from .builder import on_color
    v = cover.get("visual") or {}
    t = title_html(cover["title"])
    vis = ""
    if tpl == "poster":
        vis = f'<div class="dot"></div><div class="vis">{icon(v.get("icon", "bulb"))}</div>'
    elif tpl == "metaphor":
        vis = f'<div class="clip"><div class="vis">{icon(v.get("icon", "compass"))}</div></div>'
    elif tpl == "question":
        vis = '<div class="qm">؟</div>'
    elif tpl == "versus":
        ai = icon(v["a_icon"]) if v.get("a_icon") else ""
        bi = icon(v["b_icon"]) if v.get("b_icon") else ""
        vis = (f'<div class="halves"><div class="h a">{ai}<div>{fa.bidi_html(fa.normalize_text(v.get("a", "")))}</div></div>'
               f'<div class="mid"><b>{fa.bidi_html(fa.normalize_text(v.get("vs", "یا")))}</b></div>'
               f'<div class="h b">{bi}<div>{fa.bidi_html(fa.normalize_text(v.get("b", "")))}</div></div></div>')
    elif tpl == "strike":
        vis = f'<div class="old"><s>{fa.bidi_html(fa.normalize_text(v.get("strike", "")))}</s></div>'
    elif tpl == "number":
        vis = (f'<div class="num">{fa.bidi_html(fa.normalize_text(str(v.get("number", ""))))}</div>'
               + (f'<div class="lbl">{fa.bidi_html(fa.normalize_text(v["label"]))}</div>' if v.get("label") else ""))
    elif tpl == "diagram":
        nodes = v.get("nodes", [])[:4]
        parts = []
        for k, n in enumerate(nodes):
            if k:
                parts.append('<div class="ar"></div>')
            parts.append(f'<div class="nd{" last" if k == len(nodes) - 1 else ""}">{fa.bidi_html(fa.normalize_text(n))}</div>')
        vis = f'<div class="dg">{"".join(parts)}</div>'
    elif tpl == "terminal":
        lines = "\n".join(re.sub(r"\*([^*]+)\*", r"<b>\1</b>", html.escape(x, quote=False)) for x in v.get("lines", []))
        vis = (f'<div class="win"><div class="bar"><i></i><i></i><i></i><span>{html.escape(v.get("file", ""))}</span></div>'
               f'<pre>{lines}</pre></div>')
    elif tpl == "photo":
        p = os.path.join(reel_dir, v.get("image", ""))
        if not (v.get("image") and os.path.exists(p)):
            raise SystemExit(f"cover photo {p} not found")
        if not (v.get("source") and v.get("license")):
            raise SystemExit("cover.visual.image needs source and license")
        vis = f'<div class="ph"><img src="{img_data(p)}"></div><div class="cr">{html.escape(v.get("credit", ""))}</div>'
    elif tpl == "type":
        vis = f'<div class="big">{fa.bidi_html(fa.normalize_text(v.get("word", "")))}</div>'
    hair2 = "rgba(226,120,75,.12)" if bg.startswith("#F") else "rgba(255,255,255,.06)"
    hair3 = "rgba(243,240,234,.10)" if bg.startswith("#0") or bg.startswith("#1") else "rgba(10,10,11,.07)"
    kicker = fa.bidi_html(fa.normalize_text(cover.get("kicker", "")))
    start, maxl = fit_args(tpl)
    return f"""<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><style>
{fonts_css}
:root {{ --bg: {bg}; --ink: {ink}; --mute: {mute}; --hair: {hair}; --hair2: {hair2}; --hair3: {hair3}; --acc: {acc if cover.get('bg') != 'accent' else ink};
        --onacc: {on_color(acc)}; }}
{CSS}
</style></head><body class="{tpl}">
<div class="grain"></div>
<div class="top"><i></i><span class="k">{kicker}</span><span class="no">{fa.persian_digits(no) if no else ''}</span></div>
<div class="rule"></div>
{vis}
<div class="box"><h1 id="t">{t}</h1></div>
<div class="foot"><span>{fa.bidi_html(fa.normalize_text(foot))}</span><span class="h">{html.escape(handle or B.get('handle', ''))}</span></div>
<script>{FIT}</script>
</body></html>""", (start, maxl)
