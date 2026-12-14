"""Stage 9-10: the cover (HTML/CSS -> PNG with Playwright, faceless), caption.txt, subtitles.srt, analysis.json, and the
deliverables folder. Nothing here publishes anything: the folder is handed to the user."""
from __future__ import annotations

import base64
import glob
import hashlib
import os
import shutil
import subprocess
import time

from . import persian as fa
from .common import ROOT, Project, brand, fmt_t, load_json, out, run, save_json
from .reels import package_hash, plan_hash
from .transcribe import write_srt

PUPPETEER = os.path.expanduser("~/.cache/puppeteer")


def chrome_path():
    """a Chromium Playwright can drive without downloading one: Google Chrome, else the HyperFrames / Puppeteer
    chrome-headless-shell already on this Mac; None = Playwright's own (`playwright install chromium`)"""
    for p in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"] + \
             sorted(glob.glob(f"{PUPPETEER}/chrome-headless-shell/*/chrome-headless-shell-*/chrome-headless-shell"), reverse=True) + \
             sorted(glob.glob(f"{PUPPETEER}/chrome/*/chrome-*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"), reverse=True):
        if os.path.exists(p):
            return p
    return None


def font_css_inline():
    B = brand()
    rng = {"fa": "U+0600-06FF, U+0750-077F, U+200C-200F, U+FB50-FDFF, U+FE70-FEFF", "latin": "U+0000-00FF, U+2000-200B, U+2012-206F, U+2212"}
    css = []
    for script in ("fa", "latin"):
        for wt, f in B["type"][script].items():
            data = base64.b64encode(open(os.path.join(ROOT, "brand", "fonts", f), "rb").read()).decode()
            css.append(f'@font-face {{ font-family: "Brand"; font-weight: {wt}; src: url(data:font/woff2;base64,{data}) format("woff2"); '
                       f'unicode-range: {rng[script]}; }}')
    from .common import config, ghost
    mono = os.path.join(ghost(config()), "templates", "fonts", "jetbrains-mono-latin.woff2")
    if os.path.exists(mono):
        data = base64.b64encode(open(mono, "rb").read()).decode()
        css.append(f'@font-face {{ font-family: "Mono"; font-weight: 100 800; src: url(data:font/woff2;base64,{data}) format("woff2"); }}')
    return "\n".join(css)


def cover_html(cover, no="", foot="", handle="", reel_dir="."):
    from .covers import build_html
    return build_html(cover, no, foot, handle, font_css_inline(), reel_dir)


def render_cover(html_text, dst, fit_args=(140, 4)):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        exe = chrome_path()
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
        pg.set_content(html_text, wait_until="load")
        fit = pg.evaluate(f"document.fonts.ready.then(() => window.fit({fit_args[0]}, {fit_args[1]}))")
        fams = pg.evaluate("Array.from(document.fonts).filter(f => f.status === 'loaded').map(f => f.family + ' ' + f.weight)")
        pg.screenshot(path=dst, type="png", full_page=False)
        b.close()
    fit["fonts_loaded"] = sorted(set(fams))
    return fit


def cover(P: Project, rid, plan=None, dst=None):
    """the reel's cover from plan.cover (rf/covers.py templates). The title is checked to sit inside the profile-grid
    crop (y 240-1680) and to keep >= 76 px type, so it reads at thumbnail size."""
    plan = plan or load_json(P.reel_dir(rid, "plan.json"))
    c = dict(plan.get("cover", {}))
    sel = load_json(P.path("analysis/selection.json"))
    n = len(sel.get("selected", []))
    no = f"{plan.get('order', 0):02d}/{n:02d}" if n else ""
    html_text, fa_ = cover_html(c, no, c.get("foot", ""), reel_dir=P.reel_dir(rid))
    d = P.reel_dir(rid, "out")
    os.makedirs(d, exist_ok=True)
    if dst is None:
        open(os.path.join(d, "cover.html"), "w", encoding="utf-8").write(html_text)
    fit = render_cover(html_text, dst or os.path.join(d, "cover.png"), fa_)
    fit["template"] = c.get("template")
    fit["in_grid_crop"] = fit["top"] >= 240 and fit["bottom"] <= 1680
    fit["thumb_ok"] = fit["size"] >= 76
    if dst is None:
        save_json(os.path.join(d, "cover.fit.json"), fit)
    print(f"{rid}: cover ({c.get('template')}, title {fit['size']} px, {fit['lines']} line(s)"
          f"{', OVERFLOW' if fit['overflow'] else ''}{', VISUAL OVERFLOW' if fit.get('visual_overflow') else ''}"
          f"{'' if fit['in_grid_crop'] else ', OUTSIDE the grid crop'}{'' if fit['thumb_ok'] else ', too small for a thumbnail'})")
    if fit["overflow"] or fit.get("visual_overflow"):
        raise SystemExit(f"{rid}: the cover does not fit: shorten cover.title (or the visual's text)")
    return fit


def srt_cues(words, max_chars=42, max_words=8, max_dur=3.2, gap=0.6):
    """subtitle lines from the reel's tokens (edit seconds): one line each, broken at pauses, sentence ends and length"""
    cues, cur = [], []
    for t in words:
        if cur:
            text = " ".join(x["w"] for x in cur + [t])
            if (len(cur) >= max_words or len(text) > max_chars or t["s"] - cur[-1]["e"] > gap or t["e"] - cur[0]["s"] > max_dur
                    or fa.END_PUNCT.search(cur[-1]["w"])):
                cues.append(cur)
                cur = []
        cur.append(t)
    if cur:
        cues.append(cur)
    res = []
    for k, c in enumerate(cues):
        a = c[0]["s"]
        b = max(c[-1]["e"] + 0.3, a + 0.5)
        if k + 1 < len(cues):
            b = min(b, cues[k + 1][0]["s"] - 0.04)       # the minimum length never pushes into the next cue
        res.append((round(a, 3), round(b, 3), fa.normalize_text(" ".join(x["w"] for x in c))))
    return res


def subtitles(P: Project, rid):
    from .reels import display_tokens
    words = display_tokens(load_json(P.reel_dir(rid, "project", "build", "tokens.edit.json")), load_json(P.reel_dir(rid, "plan.json")))
    d = P.reel_dir(rid, "out")
    os.makedirs(d, exist_ok=True)
    cues = srt_cues(words)
    write_srt(os.path.join(d, "subtitles.srt"), cues)
    save_json(os.path.join(d, "subtitles.words.json"), {
        "about": "word-level timings in reel seconds (after the cut and any reordering), the display text of each word; "
                 "est=true: a word whose time was split from a respelled token by length",
        "words": [{"w": fa.normalize_text(w["w"]), "s": w["s"], "e": w["e"], "token": w["i"], **({"est": True} if w.get("est") else {})}
                  for w in words]})
    return cues


def caption(P: Project, rid):
    plan = load_json(P.reel_dir(rid, "plan.json"))
    c = plan["caption"]
    text = "\n".join(fa.normalize_text(x) for x in c["text"].strip().split("\n"))
    tags = " ".join(c.get("hashtags", []))
    body = text + (f"\n\n{tags}" if tags else "") + "\n"
    d = P.reel_dir(rid, "out")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "caption.txt"), "w", encoding="utf-8").write(body)
    title(P, rid)
    return body


def title(P: Project, rid):
    """out/title.txt: the chosen title (the publishing plan's choice), one line"""
    plan = load_json(P.reel_dir(rid, "plan.json"))
    tt = plan.get("titles") or {}
    t = tt["options"][tt.get("chosen", 0)]["text"] if tt.get("options") else (plan.get("cover", {}).get("title") or plan.get("title", ""))
    t = fa.normalize_text(t.replace("*", "")).strip()
    d = P.reel_dir(rid, "out")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "title.txt"), "w", encoding="utf-8").write(t + "\n")
    return t


def finals_name(P: Project, rid):
    plan = load_json(P.reel_dir(rid, "plan.json"))
    return f"R{plan.get('order', 0):02d} - reel-factory"


def master(P: Project, rid):
    return P.reel_dir(rid, "finals", finals_name(P, rid) + ".mp4")


def loudness_pass(src, dst, I=-14.0, TP=-1.5):
    """two-pass loudnorm on the audio only (the picture is copied, never re-encoded): Instagram's -14 LUFS"""
    m = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", src, "-af", f"loudnorm=I={I}:TP={TP}:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    import json
    j = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af",
         f"loudnorm=I={I}:TP={TP}:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
         f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true,aresample=48000",
         "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", dst + ".part.mp4"])
    os.replace(dst + ".part.mp4", dst)


def analysis(P: Project, rid, qa=None):
    plan = load_json(P.reel_dir(rid, "plan.json"))
    cands = {c["id"]: c for c in load_json(P.path("analysis/candidates.scored.json"))["candidates"]}
    sel = load_json(P.path("analysis/selection.json"))
    c = cands.get(plan.get("candidate"), {})
    R = P.reel_dir(rid, "project")
    edl = load_json(os.path.join(R, "build", "edl_map.json"), {})
    bplan = load_json(os.path.join(R, "build", "plan.json"), {})
    appr = load_json(P.path("approvals.json"), {}).get("reels", {}).get(rid, {})
    review = load_json(P.reel_dir(rid, "review.json"), {})
    segs, roles = plan.get("segments", []), plan.get("roles") or []

    def seg_of(w0):
        return next((k for k, (a, b) in enumerate(segs) if a <= w0 <= b), None)
    tt = plan.get("titles", {})
    hk = plan.get("hooks", {})
    return {
        "reel": rid, "title": (tt.get("options") or [{}])[tt.get("chosen", 0)].get("text") if tt.get("options") else plan.get("title"),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": "reel-factory + ghost-editor",
        "source": {"file": P.source, "fps": P.meta["probe"]["fps"], "size": [P.meta["probe"]["width"], P.meta["probe"]["height"]],
                   "chronological": all(segs[k][0] > segs[k - 1][0] for k in range(1, len(segs))),
                   "segments": [{"start": p["a"], "end": p["b"], "start_tc": fmt_t(p["a"]), "end_tc": fmt_t(p["b"]),
                                 "edit_start": p["start"], "edit_end": p["end"], "tokens": [p["w0"], p["w1"]],
                                 "segment": seg_of(p["w0"]), "role": roles[seg_of(p["w0"])] if roles and seg_of(p["w0"]) is not None else None}
                                for p in edl.get("pieces", [])],
                   "joins": bplan.get("joins", [])},
        "duration": bplan.get("metrics", {}).get("duration"),
        "story": plan.get("story"),
        "hook": {"chosen": (hk.get("options") or [{}])[hk.get("chosen", 0)] if hk.get("options") else None, "options": hk.get("options")},
        "titles": tt,
        "style": {**(plan.get("style") or {}), "used": bplan.get("styles_used")},
        "selection": {"candidate": plan.get("candidate"), "rank": plan.get("order"), "scores": c.get("scores"), "score": c.get("score"),
                      "rubric": P.cfg["quality"]["rubric"], "rationale": c.get("rationale"), "risks": c.get("risks"),
                      "selected_from": len(cands), "selected_total": len(sel.get("selected", []))},
        "review": review.get("rounds", [])[-1] if review.get("rounds") else None,
        "editorial_plan": {"editorial": plan.get("editorial"), "beats": plan.get("beats"), "framing": plan.get("framing"),
                           "shots": [{k: s[k] for k in ("a", "b", "shot", "start", "end", "cw", "ch", "keys") if k in s} for s in edl.get("shots", [])],
                           "captions": {k: v for k, v in plan.get("captions", {}).items()}, "video_hash": plan_hash(plan),
                           "package_hash": package_hash(plan)},
        "assets": assets_used(plan, P.reel_dir(rid)),
        "metrics": bplan.get("metrics"), "subtitle_check": load_json(os.path.join(R, "build", "subcheck.json"), None),
        "cover": plan.get("cover"), "caption": plan.get("caption"),
        "approval": appr, "qa": qa,
    }


def assets_used(plan, reel_dir):
    """every external asset in the reel with its source, licence and attribution need (from the beats, the cover and
    the asset registry the asset was fetched into)"""
    reg = load_json(os.path.join(reel_dir, "assets.json"), {"assets": []})
    by = {a["file"]: a for a in reg.get("assets", [])}
    out = []
    for b in plan.get("beats", []):
        if b.get("type") == "broll":
            out.append({"use": "broll", "file": b["src"], "source": b.get("source"), "license": b.get("license"), "credit": b.get("credit"),
                        **{k: v for k, v in by.get(b["src"], {}).items() if k in ("author", "license_url", "attribution")}})
    v = plan.get("cover", {}).get("visual") or {}
    if v.get("image"):
        out.append({"use": "cover", "file": v["image"], "source": v.get("source"), "license": v.get("license"), "credit": v.get("credit")})
    return out


DELIVER = ("cover.png", "title.txt", "caption.txt", "subtitles.srt", "subtitles.words.json")


def package(P: Project, rid, qa=None):
    """deliverables/<rid>/: reel.mp4 (audio at -14 LUFS, picture copied), cover.png, caption.txt, subtitles.srt,
    subtitles.words.json, analysis.json"""
    src = master(P, rid)
    if not os.path.exists(src):
        raise SystemExit(f"{rid}: no final render ({src}): `rf render {rid}` after the approval")
    d = P.path("deliverables", rid)
    os.makedirs(d, exist_ok=True)
    loudness_pass(src, os.path.join(d, "reel.mp4"))
    copy_package(P, rid, d)
    save_json(os.path.join(d, "analysis.json"), analysis(P, rid, qa))
    print(f"{rid}: deliverables/{rid}/ reel.mp4 cover.png caption.txt subtitles.srt analysis.json (not published)")
    return d


def copy_package(P: Project, rid, d):
    o = P.reel_dir(rid, "out")
    for f in DELIVER:
        if f == "title.txt" and not os.path.exists(os.path.join(o, f)):
            title(P, rid)
        if not os.path.exists(os.path.join(o, f)):
            if f == "subtitles.words.json":
                continue
            raise SystemExit(f"{rid}: {f} missing: run `rf assets {rid}`")
        shutil.copy(os.path.join(o, f), os.path.join(d, f))


def repackage(P: Project, rid):
    """a cover / title / caption change: new cover.png and caption.txt, copied into deliverables/ when the reel is
    already delivered. The video is NOT rendered again (its approval pins the video hash only)."""
    cover(P, rid)
    caption(P, rid)
    d = P.path("deliverables", rid)
    if os.path.exists(os.path.join(d, "reel.mp4")):
        copy_package(P, rid, d)
        an = analysis(P, rid, load_json(os.path.join(d, "analysis.json"), {}).get("qa"))
        save_json(os.path.join(d, "analysis.json"), an)
        print(f"{rid}: packaging refreshed in deliverables/{rid}/ (video untouched)")
    else:
        print(f"{rid}: packaging refreshed in reels/{rid}/out/ (no deliverable yet)")
