"""Stage 12: QA of a finished reel. Ghost Editor's render_report.py + broll_qa.py run first (finals.py qa: streams,
A/V, loudness, black / frozen frames, captions safe area, nothing over a face, the plate as shot); this adds the
checks of the deliverables folder: formats, the fps of the build, colour tags, loudness, duration, the Persian text
(caption, cover, subtitles) and that every file is there."""
from __future__ import annotations

import json
import os
import re
import subprocess

from . import persian as fa
from .common import Project, load_json, out, save_json
from .deliver import finals_name


def check(cid, ok, value, want, level="fail"):
    return {"id": cid, "status": "pass" if ok else level, "value": value, "want": want}


def probe(f):
    j = json.loads(out(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,color_primaries,color_transfer,"
                        "color_space,sample_rate,channels,profile", "-of", "json", f]))
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), {})
    n, d = map(int, v.get("r_frame_rate", "0/1").split("/"))
    return v, a, float(j["format"]["duration"]), n / max(1, d)


def loudness(f):
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", f, "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", e)
    TP = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", e)
    return (float(I[-1]) if I else None), (float(TP[-1]) if TP else None)


def text_lint(name, s):
    """Persian typography in a deliverable text: Persian ی / ک, Persian punctuation, no space-separated می / ها"""
    issues = []
    if re.search(r"[يك]", s):
        issues.append("Arabic ي/ك")
    for line in s.split("\n"):
        if fa.has_persian(line) and re.search(r"(?<![A-Za-z0-9])[?;](?![A-Za-z0-9])", line):
            issues.append("Latin ? or ; in a Persian line")
        if re.search(r"(^|\s)ن?می\s+[\u0600-\u06FF]", line):
            issues.append("می without ZWNJ")
    return check(f"text_{name}", not issues, ", ".join(sorted(set(issues))) or "ok", "Persian typography")


def ghost_summary(P: Project, rid):
    rep = P.reel_dir(rid, "finals", finals_name(P, rid) + ".qa.json")
    if not os.path.exists(rep):
        return None
    d = load_json(rep)
    return {"status": d["summary"]["status"], "file": rep,
            "checks": [{"id": c["id"], "status": c["status"], "value": c.get("value")} for c in d["checks"]]}


def qa(P: Project, rid):
    d = P.path("deliverables", rid)
    res = []
    need = ["reel.mp4", "cover.png", "title.txt", "caption.txt", "subtitles.srt", "analysis.json"]
    miss = [f for f in need if not os.path.exists(os.path.join(d, f))]
    res.append(check("files", not miss, ", ".join(miss) or "all 6", "reel.mp4 cover.png title.txt caption.txt subtitles.srt analysis.json"))
    fps_want = P.meta["fps"]
    if os.path.exists(os.path.join(d, "reel.mp4")):
        v, a, dur, fps = probe(os.path.join(d, "reel.mp4"))
        res.append(check("video", v.get("codec_name") == "h264" and (v.get("width"), v.get("height")) == (1080, 1920) and v.get("pix_fmt") == "yuv420p",
                         f"{v.get('codec_name')} {v.get('width')}x{v.get('height')} {v.get('pix_fmt')}", "h264 1080x1920 yuv420p"))
        res.append(check("fps", abs(fps - fps_want) < 0.02, f"{fps:g}", f"{fps_want} (the source's own rate)"))
        res.append(check("color_tags", all(v.get(k) == "bt709" for k in ("color_primaries", "color_transfer", "color_space")),
                         f"{v.get('color_primaries')}/{v.get('color_transfer')}/{v.get('color_space')}", "bt709 (SDR, as shot)"))
        res.append(check("audio", a.get("codec_name") == "aac" and a.get("sample_rate") == "48000", f"{a.get('codec_name')} {a.get('sample_rate')}", "aac 48 kHz"))
        D = P.cfg["selection"]["duration"]
        res.append(check("duration", D["min"] - 1 <= dur <= D["max"] + 2, f"{dur:.1f} s", f"{D['min']}-{D['max']} s", "warn"))
        I, TP = loudness(os.path.join(d, "reel.mp4"))
        res.append(check("loudness", I is not None and abs(I + 14) <= 1.0 and (TP is None or TP <= -1.0), f"{I} LUFS, TP {TP}", "-14 ±1 LUFS, TP <= -1 dBFS", "warn"))
    if os.path.exists(os.path.join(d, "cover.png")):
        from PIL import Image
        im = Image.open(os.path.join(d, "cover.png"))
        res.append(check("cover", im.size == (1080, 1920), f"{im.size[0]}x{im.size[1]}", "1080x1920"))
        fit = load_json(P.reel_dir(rid, "out", "cover.fit.json"), {})
        res.append(check("cover_fit", fit and not fit.get("overflow") and any("Brand" in x for x in fit.get("fonts_loaded", [])),
                         f"{fit.get('size')} px, {fit.get('lines')} lines, fonts {len(fit.get('fonts_loaded', []))}", "title fits, Estedad loaded"))
    if os.path.exists(os.path.join(d, "caption.txt")):
        cap = open(os.path.join(d, "caption.txt"), encoding="utf-8").read()
        tags = re.findall(r"#[\w\u200c]+", cap)
        res.append(check("caption_len", len(cap) <= 2200 and len(tags) <= 5, f"{len(cap)} chars, {len(tags)} hashtags", "<= 2200, <= 5 hashtags"))
        res.append(text_lint("caption", cap))
    if os.path.exists(os.path.join(d, "subtitles.srt")):
        srt = open(os.path.join(d, "subtitles.srt"), encoding="utf-8").read()
        times = re.findall(r"(\d\d):(\d\d):(\d\d),(\d\d\d) --> (\d\d):(\d\d):(\d\d),(\d\d\d)", srt)
        secs = [(int(a) * 3600 + int(b) * 60 + int(c) + int(d_) / 1000, int(e) * 3600 + int(f) * 60 + int(g) + int(h) / 1000)
                for a, b, c, d_, e, f, g, h in times]
        mono = all(x[0] < x[1] for x in secs) and all(secs[k][0] >= secs[k - 1][1] - 1e-3 for k in range(1, len(secs)))
        res.append(check("srt", bool(secs) and mono and "\u200f" in srt, f"{len(secs)} cues, ordered={mono}", "ordered cues, RTL marks"))
        res.append(text_lint("subtitles", srt))
    g = ghost_summary(P, rid)
    if g:
        hard = [c["id"] for c in g["checks"] if c["status"] == "fail"]
        res.append(check("ghost_editor_qa", g["status"] != "fail", f"{g['status']}" + (f" ({', '.join(hard)})" if hard else ""),
                         "render_report + broll_qa pass", "fail" if hard else "warn"))
    status = "fail" if any(r["status"] == "fail" for r in res) else "warn" if any(r["status"] == "warn" for r in res) else "pass"
    rep = {"status": status, "checks": res, "ghost_editor": g}
    save_json(P.reel_dir(rid, "out", "qa.json"), rep)
    if os.path.exists(os.path.join(d, "analysis.json")):
        an = load_json(os.path.join(d, "analysis.json"))
        an["qa"] = rep
        save_json(os.path.join(d, "analysis.json"), an)
    print(f"QA {rid}: {status.upper()}")
    for r in res:
        if r["status"] != "pass":
            print(f"  {r['status'].upper():<5} {r['id']}: {r['value']} (want {r['want']})")
    return rep
