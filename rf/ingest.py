"""Stage 0-1: register the source (read only, never re-encoded in place) and make the cached analysis inputs once:
probe, 48 kHz / 16 kHz audio, a 5 fps analysis proxy, the face track (Ghost Editor's face_track.py, YuNet) in source
pixels, and a contact sheet."""
from __future__ import annotations

import json
import os
import re
import time

from .common import PY, Project, ROOT, config, file_sig, ghost, load_json, out, run, save_json, sig


def probe(src):
    j = json.loads(out(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,pix_fmt,"
                        "color_space,color_transfer,color_primaries,color_range,channels,sample_rate:stream_side_data=rotation",
                        "-of", "json", src]))
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    num, den = map(int, v["r_frame_rate"].split("/"))
    w, h = int(v["width"]), int(v["height"])
    rot = next((abs(int(float(sd.get("rotation", 0)))) for sd in v.get("side_data_list", []) if "rotation" in sd), 0)
    if rot in (90, 270):
        w, h = h, w
    return {"duration": float(j["format"]["duration"]), "width": w, "height": h, "fps": num / den, "fps_frac": v["r_frame_rate"],
            "vcodec": v["codec_name"], "pix_fmt": v.get("pix_fmt"), "color_transfer": v.get("color_transfer"),
            "color_space": v.get("color_space"), "color_primaries": v.get("color_primaries"), "color_range": v.get("color_range"),
            "audio": {"codec": a["codec_name"], "channels": a.get("channels"), "rate": a.get("sample_rate")} if a else None}


def plate_fps(src_fps):
    """the reel's frame rate: the source's own when it is a delivery rate (24 / 25 / 30), half of 50 / 60 (every other
    frame, no blending), else 30"""
    for f in (23.976, 24, 25, 29.97, 30):
        if abs(src_fps - f) < 0.02:
            return round(src_fps) if abs(src_fps - round(src_fps)) < 0.02 else src_fps
    for f in (50, 59.94, 60):
        if abs(src_fps - f) < 0.05:
            return round(src_fps / 2)
    return 30


def slugify(s):
    s = re.sub(r"[^\w\-]+", "-", os.path.splitext(os.path.basename(s))[0].lower()).strip("-")
    return re.sub(r"-+", "-", s) or "video"


def init(source, slug=None):
    source = os.path.abspath(os.path.expanduser(source))
    if not os.path.exists(source):
        raise SystemExit(f"no such file: {source}")
    slug = slug or slugify(source)
    P = Project(os.path.join(ROOT, config()["projects_dir"], slug))
    os.makedirs(P.dir, exist_ok=True)
    if os.path.exists(P.path("project.json")):
        meta = P.meta
        if meta["source"] != source:
            raise SystemExit(f"{P.dir} already holds {meta['source']}")
        print(f"{slug}: already registered")
        return P
    pr = probe(source)
    if pr["height"] < 2000:
        print(f"WARNING: the source is {pr['width']}x{pr['height']}, not 4K: the 9:16 crop will be upscaled")
    if pr["color_transfer"] in ("arib-std-b67", "smpte2084"):
        print("WARNING: HDR source: the plate step tone-maps it with Ghost Editor's grade_lib.py sdr-vf (SDR BT.709)")
    meta = {"slug": slug, "source": source, "source_sig": file_sig(source), "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "probe": pr, "fps": plate_fps(pr["fps"])}
    save_json(P.path("project.json"), meta)
    for d in ("cache", "transcript", "analysis", "reels", "deliverables"):
        os.makedirs(P.path(d), exist_ok=True)
    print(f"{slug}: {pr['width']}x{pr['height']} {pr['fps']:.3f} fps, {pr['duration'] / 60:.1f} min -> reels at {meta['fps']} fps")
    print(f"project: {P.dir}")
    return P


def ingest(P: Project, force=False):
    m, cfg = P.meta, P.cfg["analysis"]
    src = m["source"]
    if file_sig(src) != m["source_sig"]:
        raise SystemExit("the source file changed since `rf init` (size / mtime / content): re-init the project")
    pr = m["probe"]

    # audio: lossless decode once (48 kHz mono 24-bit for the reels, 16 kHz mono for Whisper)
    s = sig("audio", m["source_sig"])
    if force or not P.stage_ok("audio", s, ["cache/audio48k.wav", "cache/audio16k.wav"]):
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s24le", P.path("cache/audio48k.wav")])
        run(["ffmpeg", "-v", "error", "-y", "-i", P.path("cache/audio48k.wav"), "-ar", "16000", "-c:a", "pcm_s16le", P.path("cache/audio16k.wav")])
        P.stamp("audio", s)
    else:
        print("audio: cached")

    # analysis proxy: 1080p at the face-track rate, a keyframe a second (face_track.py seeks every sample)
    fps, ph = cfg["face_fps"], 1080 if pr["height"] >= 1080 else pr["height"]
    s = sig("proxy", m["source_sig"], fps, ph)
    if force or not P.stage_ok("proxy", s, ["cache/proxy.mp4"]):
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-an", "-vf", f"fps={fps},scale=-2:{ph}",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-g", str(fps), "-pix_fmt", "yuv420p", P.path("cache/proxy.mp4")])
        P.stamp("proxy", s)
    else:
        print("proxy: cached")

    # face track: Ghost Editor's face_track.py (YuNet) on the proxy, scaled back to source pixels
    s = sig("face", m["source_sig"], fps, ph)
    if force or not P.stage_ok("face", s, ["analysis/face_src.json"]):
        G = ghost(P.cfg)
        run([os.path.expanduser("~/.venvs/media/bin/python") if os.path.exists(os.path.expanduser("~/.venvs/media/bin/python")) else PY,
             os.path.join(G, "scripts", "face_track.py"), P.path("cache/proxy.mp4"), "--out", P.path("cache/face_proxy.json"), "--fps", str(fps)])
        f = load_json(P.path("cache/face_proxy.json"))
        k = pr["height"] / f["h"]
        samples = [[s_[0]] + ([None] if s_[1] is None else [round(v * k) for v in s_[1:]]) for s_ in f["samples"]]
        save_json(P.path("analysis/face_src.json"), {"fps": f["fps"], "w": pr["width"], "h": pr["height"], "samples": samples,
                                                     "from": "ghost-editor scripts/face_track.py (YuNet) on cache/proxy.mp4"})
        P.stamp("face", s)
        found = sum(1 for x in samples if x[1] is not None)
        print(f"face: {found}/{len(samples)} samples with a face")
    else:
        print("face: cached")

    # contact sheet: one frame a minute (for a first look at framing and the set)
    if force or not os.path.exists(P.path("cache/sheet.jpg")):
        n = max(1, int(pr["duration"] // 60))
        cols = 6
        rows = min(6, (n + cols - 1) // cols)
        run(["ffmpeg", "-v", "error", "-y", "-i", P.path("cache/proxy.mp4"), "-vf",
             f"fps=1/{max(1, pr['duration'] / (cols * rows)):.2f},scale=320:-2,tile={cols}x{rows}", "-frames:v", "1", "-update", "1",
             P.path("cache/sheet.jpg")])
    print(f"ingest done: {P.dir}/cache")
