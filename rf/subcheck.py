"""Automated caption checks for a built reel (run by `rf build`): the built index.html is opened in Chrome (Playwright)
with the brand fonts and every caption card is laid out as it is shown. It FAILS on:

  layout   more than 2 lines, a card outside the safe area (top / bottom / the right-hand UI inset)
  order    the words not in reading order: Persian words (and whole English islands) right to left, line by line;
           the words inside an English island left to right
  shift    the accent overlay of a word not exactly on its word, or any word box moving when a word is lit
  fonts    the brand face not loaded (Persian would fall back to a system face)
  timing   word highlight times not in order, or outside their card's window

It writes build/subcheck.json. Pure layout: GSAP is not needed (the timeline script may fail to load offline; the DOM
is what is measured)."""
from __future__ import annotations

import os

from .common import brand, load_json, save_json

JS = r"""
() => {
  const out = [];
  document.querySelectorAll('.cap').forEach(c => {
    c.style.opacity = 1; c.style.transform = 'none'; c.style.filter = 'none';
  });
  const R = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  document.querySelectorAll('.cap').forEach(c => {
    const words = [...c.querySelectorAll('.w')].map(w => {
      const island = w.closest('bdi[dir="ltr"]');
      const f = w.querySelector('.f');
      if (f) { f.style.width = '100%'; f.style.opacity = 1; }
      const fr = f && f.firstElementChild ? R(f.firstElementChild) : null;
      if (f) { f.style.width = ''; f.style.opacity = ''; }
      return { id: w.id, text: w.firstChild ? w.textContent.slice(0, w.textContent.length / 2) : '', box: R(w), f: fr,
               island: island ? [...c.querySelectorAll('bdi[dir="ltr"]')].indexOf(island) : -1 };
    });
    // light each word in turn (overlay fully shown, base white) and re-measure every word box
    let moved = 0;
    const before = words.map(w => w.box.join(','));
    c.querySelectorAll('.w').forEach(w => {
      const f = w.querySelector('.f');
      if (!f) return;
      f.style.opacity = 1; f.style.width = '100%'; w.style.color = '#fff';
      const now = [...c.querySelectorAll('.w')].map(x => R(x).join(','));
      if (now.join('|') !== before.join('|')) moved++;
      f.style.opacity = ''; f.style.width = ''; w.style.color = '';
    });
    out.push({ id: c.id, box: R(c), words, moved });
  });
  const fonts = [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family + ' ' + f.weight);
  return { caps: out, fonts };
}
"""


def units(words):
    """consecutive words -> reading units: one Persian word, or one whole English island"""
    out = []
    for w in words:
        if w["island"] >= 0 and out and out[-1]["island"] == w["island"]:
            out[-1]["words"].append(w)
        else:
            out.append({"island": w["island"], "words": [w]})
    for u in out:
        bs = [w["box"] for w in u["words"]]
        u["box"] = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
    return out


def line_of(box, lines, tol=8):
    for k, y in enumerate(lines):
        if abs(box[1] - y) <= tol:
            return k
    lines.append(box[1])
    return len(lines) - 1


def judge(cap, safe, tol=1.5):
    """problems with one measured caption card (pure, unit-tested)"""
    errs = []
    ws = cap["words"]
    if not ws:
        return errs
    lines = []
    for w in ws:
        w["line"] = line_of(w["box"], lines)
    if len(lines) > 2:
        errs.append(f"{cap['id']}: {len(lines)} lines (max 2)")
    x0, y0, x1, y1 = cap["box"]
    wx0 = min(w["box"][0] for w in ws)
    wx1 = max(w["box"][2] for w in ws)
    wy1 = max(w["box"][3] for w in ws)
    if wx0 < safe["left"] - tol or wx1 > safe["right"] + tol:
        errs.append(f"{cap['id']}: words span x {wx0:.0f}-{wx1:.0f}, outside the safe {safe['left']}-{safe['right']}")
    if y0 < safe["top"] - tol or wy1 > safe["bottom"] + tol:
        errs.append(f"{cap['id']}: y {y0:.0f}-{wy1:.0f} outside the safe {safe['top']}-{safe['bottom']}")
    us = units(ws)
    for k in range(1, len(us)):
        if us[k]["island"] >= 0 and us[k - 1]["island"] >= 0:
            errs.append(f"{cap['id']}: «{us[k - 1]['words'][-1]['text']} {us[k]['words'][0]['text']}» are in separate English islands: "
                        "the phrase reads reversed in a right-to-left line (they must share one island)")
    for k in range(1, len(us)):
        a, b = us[k - 1], us[k]
        la, lb = line_of(a["box"], lines), line_of(b["box"], lines)
        if lb < la or (lb == la and b["box"][2] > a["box"][0] + tol):
            errs.append(f"{cap['id']}: «{b['words'][0]['text']}» is not after «{a['words'][-1]['text']}» in right-to-left order")
    for u in us:
        if u["island"] < 0:
            continue
        for p, q in zip(u["words"], u["words"][1:]):
            if p["line"] == q["line"] and q["box"][0] < p["box"][2] - tol:
                errs.append(f"{cap['id']}: English words «{p['text']} {q['text']}» are not left to right")
    for w in ws:
        if w["f"] and max(abs(i - j) for i, j in zip(w["f"], w["box"])) > tol:
            errs.append(f"{cap['id']}: the highlight of «{w['text']}» is off its word by "
                        f"{max(abs(i - j) for i, j in zip(w['f'], w['box'])):.1f}px")
    if cap.get("moved"):
        errs.append(f"{cap['id']}: words moved when {cap['moved']} word(s) were lit")
    return errs


def timing(caps):
    """word highlight times must run forward and sit inside their card's window"""
    errs = []
    for c in caps:
        prev = -1.0
        for w in c.get("words", []):
            if w["s"] < prev - 1e-3:
                errs.append(f"{c['id']}: «{w['w']}» starts before the word before it")
            if w["s"] > c["b"] + 0.05 or w["e"] < c["a"] - 0.6:
                errs.append(f"{c['id']}: «{w['w']}» ({w['s']:.2f}-{w['e']:.2f}) is outside its card ({c['a']:.2f}-{c['b']:.2f})")
            prev = w["s"]
    return errs


def check_build(P, rid, strict=True):
    from playwright.sync_api import sync_playwright

    from .deliver import chrome_path
    R = P.reel_dir(rid, "project")
    B = brand()
    built = load_json(os.path.join(R, "build", "plan.json"), {})
    caps_meta = built.get("captions", [])
    safe = {"left": B["grid"]["margin"] - 30, "right": 1080 - B["grid"]["right_ui_inset"] + 30,
            "top": 200, "bottom": B["captions"]["max_bottom"] + 10}
    with sync_playwright() as p:
        exe = chrome_path()
        br = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        pg = br.new_page(viewport={"width": 1080, "height": 1920})
        pg.route("**/*", lambda r: r.abort() if r.request.url.startswith("http") else r.continue_())
        pg.goto("file://" + os.path.join(R, "index.html"), wait_until="load")
        pg.evaluate("document.fonts.ready")
        res = pg.evaluate(JS)
        br.close()
    errs = []
    if not any(f.startswith(B["type"]["family"]) for f in res["fonts"]):
        errs.append("the brand font did not load")
    for c in res["caps"]:
        errs += judge(c, safe)
    errs += timing(caps_meta)
    est = sum(1 for c in caps_meta for w in c.get("words", []) if w.get("est"))
    rep = {"status": "fail" if errs else "pass", "cards": len(res["caps"]), "words": sum(len(c["words"]) for c in res["caps"]),
           "estimated_word_times": est, "errors": errs, "fonts": sorted(set(res["fonts"]))}
    save_json(os.path.join(R, "build", "subcheck.json"), rep)
    print(f"{rid}: caption check {rep['status'].upper()} ({rep['cards']} cards, {rep['words']} words, "
          f"{est} word time(s) estimated from a respelling)")
    for e in errs[:20]:
        print("  FAIL " + e)
    if errs and strict:
        raise SystemExit(f"{rid}: caption check failed (build/subcheck.json)")
    return rep


def check_lines(lines, out_png=None, mode="color"):
    """render caption lines (lists of display words) exactly as a reel does (builder CSS, brand fonts, karaoke spans),
    light every word in turn, judge each card, and optionally save a strip of the states: the check for mixed
    Persian-English typography outside any reel (`rf captest`, tests/test_captest.py)."""
    import base64
    import tempfile

    from playwright.sync_api import sync_playwright

    from . import persian as fa
    from .builder import CSS
    from .deliver import chrome_path, font_css_inline
    B = brand()
    css = CSS
    for k, v in {"%FAM%": "Brand", "%PAPER%": B["colors"]["paper"], "%INK%": B["colors"]["ink"], "%LAT%": str(B["type"]["latin_scale"]),
                 "%CS%": str(B["type"]["caption_size"]), "%CW%": str(B["type"]["caption_weight"]), "%ML%": str(B["grid"]["margin"]),
                 "%MR%": str(B["grid"]["right_ui_inset"])}.items():
        css = css.replace(k, v)
    cards = []
    for k, words in enumerate(lines):
        words = [fa.normalize_text(w) for w in words]
        ids = [f"c{k}w{j}" for j in range(len(words))]
        cards.append(f'<div class="cap b k-{mode}" id="c{k}" style="top:{120 + k * 230}px;opacity:1;--acc:{B["colors"]["accent"]};--up:.72">'
                     f'<span class="ct">{fa.tokens_html(words, word_ids=ids)}</span></div>')
    page = (f'<!doctype html><html lang="fa"><head><meta charset="utf-8"><style>{font_css_inline()}\nbody{{margin:0;background:#556}}'
            f'#root{{position:relative;width:1080px;height:{240 + 230 * len(lines)}px}}{css}</style></head><body><div id="root">{"".join(cards)}</div></body></html>')
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(page)
        path = f.name
    with sync_playwright() as p:
        exe = chrome_path()
        br = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        pg = br.new_page(viewport={"width": 1080, "height": 240 + 230 * len(lines)})
        pg.goto("file://" + path, wait_until="load")
        pg.evaluate("document.fonts.ready")
        res = pg.evaluate(JS)
        if out_png:
            # a strip: every card with its k-th word lit, for k = 0, 1, 2
            shots = []
            for k in range(3):
                pg.evaluate(f"""document.querySelectorAll('.cap').forEach(c => {{ const ws = c.querySelectorAll('.w');
                    ws.forEach((w, j) => {{ const f = w.querySelector('.f'); f.style.opacity = j === {k} ? 1 : 0; f.style.width = '100%';
                    w.style.color = j <= {k} ? '#fff' : ''; }}); }})""")
                shots.append(pg.screenshot(type="png"))
            from io import BytesIO

            from PIL import Image
            ims = [Image.open(BytesIO(s)) for s in shots]
            strip = Image.new("RGB", (sum(i.size[0] for i in ims), ims[0].size[1]))
            x = 0
            for im in ims:
                strip.paste(im, (x, 0))
                x += im.size[0]
            strip.save(out_png)
        br.close()
    os.unlink(path)
    safe = {"left": B["grid"]["margin"] - 30, "right": 1080 - B["grid"]["right_ui_inset"] + 30, "top": 0, "bottom": 99999}
    errs = []
    if not any(f.startswith("Brand") for f in res["fonts"]):
        errs.append("the brand font did not load")
    for c in res["caps"]:
        errs += judge(c, safe)
    return errs, res
