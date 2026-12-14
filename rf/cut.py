"""Stage 6: one reel's cut, straight from the 4K source (one decode, one high-quality encode):

  assets/plate.mp4       1080x1920 at the reel fps, face-aware 9:16 crop per piece / shot (wide = full height,
                         tight = 1:1 source pixels), no grade / filter / sharpening, BT.709 tags, its last frame held
                         for the tail (so Ghost Editor's builder does not re-encode it again)
  assets/voice.wav       the same frame-snapped ranges from the lossless 48 kHz decode, 15 ms fades at joins, -16 LUFS
  build/edl_map.json     pieces in source and edit seconds (+ the camera path of each shot)
  build/words.json       the reel's tokens in edit seconds (Whisper format, for Ghost Editor's Reel base)
  build/tokens.edit.json the same with token indices and the display text (captions, SRT)
  build/face.json        the face in plate pixels and edit seconds, transformed from the source face track

Cut points sit on word times (never Whisper segment times): a = word start - pre_roll, b = word end + post_roll, each
clamped to the middle of the silence next to it so no neighbouring word is clipped.
"""
from __future__ import annotations

import os

from . import reframe as rf_
from .common import Project, file_sig, load_json, out, run, save_json, sig, slot
from .transcribe import load_tokens


def split_pauses(toks, segs, max_pause):
    """split plan segments at silences longer than max_pause seconds between two words: only silence is removed,
    never a word, so the meaning and the words stay exactly as spoken"""
    out_ = []
    for w0, w1 in segs:
        if not (0 <= w0 <= w1 < len(toks)):
            raise SystemExit(f"segment {[w0, w1]} is outside the transcript (0..{len(toks) - 1})")
        a = w0
        for i in range(w0, w1):
            if max_pause and toks[i + 1]["s"] - toks[i]["e"] > max_pause:
                out_.append([a, i])
                a = i + 1
        out_.append([a, w1])
    return out_


def check_segments(segs, n_tokens):
    """segments are in NARRATIVE order (a reel may open on a line from minute 24 and go back to minute 5) but no token
    may be used twice: overlapping ranges would repeat speech"""
    seen = set()
    for w0, w1 in segs:
        if not (0 <= w0 <= w1 < n_tokens):
            raise SystemExit(f"segment {[w0, w1]} is outside the transcript (0..{n_tokens - 1})")
        r = set(range(w0, w1 + 1))
        if r & seen:
            raise SystemExit(f"segment {[w0, w1]} overlaps another segment: a token may be used once")
        seen |= r


def piece_bounds(toks, segs, fps, pre, post, max_pause=None):
    """plan segments [[w0, w1], ...] (token indices, inclusive, in narrative order) -> frame-snapped source ranges
    [(a, b, w0, w1)] in edit order. Each edge sits at most `pre` / `post` from its word and never past the middle of the
    silence to the neighbouring word, so a piece never contains a word of another piece."""
    check_segments(segs, len(toks))
    res = []
    for w0, w1 in split_pauses(toks, segs, max_pause):
        a = toks[w0]["s"] - pre
        if w0 > 0:
            a = max(a, (toks[w0 - 1]["e"] + toks[w0]["s"]) / 2)
        b = toks[w1]["e"] + post
        if w1 + 1 < len(toks):
            b = min(b, (toks[w1]["e"] + toks[w1 + 1]["s"]) / 2)
        a, b = round(max(0.0, a) * fps) / fps, round(b * fps) / fps
        if res and w0 == res[-1][3] + 1 and a <= res[-1][1] + 0.5 / fps:    # continuous in the source: one piece
            res[-1] = (res[-1][0], max(b, res[-1][1]), res[-1][2], w1)
        else:
            res.append((a, b, w0, w1))
    for k in range(len(res)):
        for j in range(k):
            if res[k][0] < res[j][1] - 1e-6 and res[j][0] < res[k][1] - 1e-6:
                raise SystemExit(f"pieces {j} and {k} overlap in the source ({res[j][:2]} / {res[k][:2]})")
    return res


def join_punches(toks, segs, joins, hold=2.4):
    """tight framing ranges that hide jump cuts: for every join whose style is `punch` (the default for a join between
    segments that are not continuous in the source), the first ~hold seconds of the next segment go tight; when the
    segment before already ends tight, the next one stays wide (the framing CHANGES across the join either way)"""
    style = {j.get("after"): j.get("style", "punch") for j in joins or []}
    out = []
    for k in range(1, len(segs)):
        (p0, p1), (n0, n1) = segs[k - 1], segs[k]
        if n0 == p1 + 1 or style.get(k - 1, "punch") != "punch":
            continue
        end = n0
        while end < n1 and toks[end + 1]["e"] - toks[n0]["s"] <= hold:
            end += 1
        out.append([n0, end])
    return out


def silences(audio, a, b, noise_db, min_sil):
    """[(s0, s1)] source-second silences inside [a, b] (ffmpeg silencedetect on the lossless decode)"""
    import re
    import subprocess
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", audio, "-af",
                        f"silencedetect=noise={noise_db}dB:d={min_sil}", "-f", "null", "-"], capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", e)]
    en = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", e)]
    return [(a + x, a + y) for x, y in zip(st, en)]


def trim_silences(pieces, toks, audio, fps, noise_db=-38, min_sil=0.8, keep=0.2):
    """cut real silences out of pieces: Whisper stretches a word over a pause, so word gaps miss some of them. A silence
    is cut only where no word starts inside it; `keep` seconds of air stay on each side."""
    out_ = []
    for a, b, w0, w1 in pieces:
        cur = [a, b, w0, w1]
        for s0, s1 in silences(audio, a, b, noise_db, min_sil):
            if s1 - s0 < min_sil or not (cur[0] < s0 and s1 < cur[1]):
                continue
            if any(s0 + 0.05 < toks[i]["s"] < s1 - 0.05 for i in range(cur[2], cur[3] + 1)):
                continue
            x, y = round((s0 + keep) * fps) / fps, round((s1 - keep) * fps) / fps
            nxt = next((i for i in range(cur[2], cur[3] + 1) if toks[i]["s"] >= s1 - 0.05), None)
            if nxt is None or nxt == cur[2] or y - x < 0.2:
                continue
            out_.append((cur[0], x, cur[2], nxt - 1))
            cur = [y, cur[1], nxt, cur[3]]
        out_.append(tuple(cur))
    return out_


def shot_cuts(toks, pieces, tight, fps):
    """split pieces into shots: tight ranges [[w0, w1]] become tight sub-pieces, switching in the silence before w0 and
    after w1. Sub-pieces shorter than 1 s are merged into their neighbour."""
    marks = []
    for w0, w1 in tight or []:
        t0 = (toks[w0 - 1]["e"] + toks[w0]["s"]) / 2 if w0 > 0 else toks[w0]["s"]
        t1 = (toks[w1]["e"] + toks[w1 + 1]["s"]) / 2 if w1 + 1 < len(toks) else toks[w1]["e"]
        marks.append((round(t0 * fps) / fps, round(t1 * fps) / fps))
    subs = []
    for a, b, *_ in pieces:
        cuts = sorted({a, b} | {t for m in marks for t in m if a < t < b})
        for x, y in zip(cuts, cuts[1:]):
            mid = (x + y) / 2
            shot = "tight" if any(m0 <= mid < m1 for m0, m1 in marks) else "wide"
            if subs and subs[-1]["piece_end"] == x and (y - x < 1.0 or subs[-1]["shot"] == shot):
                subs[-1]["b"] = y
                subs[-1]["piece_end"] = y
                continue
            subs.append({"a": x, "b": y, "shot": shot, "piece_end": y, "first_in_piece": x == a})
    # a short first shot of a piece: merge it forward
    merged = []
    for s in subs:
        if merged and not s["first_in_piece"] and merged[-1]["b"] - merged[-1]["a"] < 1.0:
            merged[-1]["b"], merged[-1]["shot"] = s["b"], s["shot"]
        else:
            merged.append(s)
    for s in merged:
        s.pop("piece_end", None)
    return merged


def scene_cuts(src, a, b):
    """the source's own hard cuts in [a, b] at full frame rate (ffmpeg scdet on a small decode): an edited source
    cuts between framings and angles, and the virtual camera jumps only there"""
    import re
    import subprocess
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src,
                        "-an", "-vf", "scale=320:-2,scdet=threshold=14", "-f", "null", "-"], capture_output=True, text=True).stderr
    return [round(a + float(x), 3) for x in re.findall(r"lavfi\.scd\.time: ?(-?[\d.]+)", e)]


def camera(P: Project, subs, face, pr, cfg):
    rc, cc = cfg["reframe"], cfg["cut"]
    for s in subs:
        s["cuts"] = scene_cuts(P.source, s["a"], s["b"])
        zoom = cc["tight_zoom"] if s["shot"] == "tight" else 1.0
        cw, ch = rf_.crop_size(pr["width"], pr["height"], zoom)
        tr = rf_.face_track(face["samples"], s["a"], s["b"])
        keys = rf_.plan_path(tr, s["a"], s["b"], cw, pr["width"], face["fps"], rc["smooth_window"], rc["dead_zone"],
                             rc["move_seconds"], rc["min_hold"], s["cuts"], rc.get("settle", 1.2))
        y = rf_.eyes_top(tr, ch, pr["height"], rc["eyes_y_tight"])
        s.update({"cw": cw, "ch": ch, "y": y, "keys": keys, "faces": len(tr)})
        if not tr:
            print(f"  WARN no face in {s['a']:.2f}-{s['b']:.2f}: the crop holds the frame centre")
    return subs


def mean_rgb(src, t, vf):
    """mean R, G, B (0-255) of one frame of src at t after vf"""
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-vf", f"{vf},scale=64:-2,format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    n = len(raw) // 3 or 1
    return [sum(raw[c::3]) / n for c in range(3)]


def color_check(src, plate, subs, fps, tol=4.0):
    """the plate must keep the source's colour: per shot, the mean R/G/B of the plate's middle frame against the same
    crop decoded straight from the source (catches channel swaps, matrix or range errors; the scale filter differs
    only in sharpness, which a mean ignores)"""
    t0, worst = 0.0, 0.0
    for s in subs:
        mid = (s["b"] - s["a"]) / 2
        x = rf_.x_at(s["keys"], s["a"] + mid) - s["cw"] / 2
        a = mean_rgb(src, s["a"] + mid, f"crop={s['cw']}:{s['ch']}:{x:.0f}:{s['y']}")
        b = mean_rgb(plate, t0 + mid, "null")
        d = max(abs(i - j) for i, j in zip(a, b))
        worst = max(worst, d)
        if d > tol:
            raise SystemExit(f"COLOUR: plate differs from the source at {s['a'] + mid:.2f} s: source RGB "
                             f"{[round(v) for v in a]} vs plate {[round(v) for v in b]} (max {d:.1f} > {tol})")
        t0 += s["frames"] / fps
    return worst


def frames(f):
    r = out(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets",
             "-of", "csv=p=0", f]).strip()
    return int(r or 0)


def encode_plate(P: Project, R, subs, fps, pr, cfg):
    cc, rc = cfg["cut"], cfg["reframe"]
    src = P.source
    sdr = ""
    if pr.get("color_transfer") in ("arib-std-b67", "smpte2084"):
        from .common import ghost
        sdr = out(["python3", os.path.join(ghost(cfg), "scripts", "grade_lib.py"), "sdr-vf", src, os.path.join(R, "build", "sdr.cube")]).strip() + ","
    ins, fc, total = [], [], 0
    for i, s in enumerate(subs):
        n = round((s["b"] - s["a"]) * fps)
        s["frames"] = n
        total += n
        ins += ["-ss", f"{s['a']:.4f}", "-t", f"{s['b'] - s['a'] + 1.0:.4f}", "-i", src]
        xe = rf_.ffmpeg_x_expr(s["keys"], s["a"], s["cw"])
        fc.append(f"[{i}:v]{sdr}fps={fps},trim=end_frame={n},setpts=PTS-STARTPTS,"
                  f"crop=w={s['cw']}:h={s['ch']}:x='{xe}':y={s['y']}:exact=1,"
                  f"scale=1080:1920:flags=lanczos+accurate_rnd+full_chroma_int:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p[v{i}]")
    fc.append("".join(f"[v{i}]" for i in range(len(subs))) + f"concat=n={len(subs)}:v=1:a=0,"
              f"tpad=stop_mode=clone:stop_duration={cc['tail_hold']}[out]")
    dst = os.path.join(R, "assets", "plate.mp4")
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[out]", "-an",
         "-c:v", "libx264", "-preset", "slow", "-crf", str(cc["plate_crf"]), "-g", str(int(round(fps))), "-pix_fmt", "yuv420p",
         "-r", str(fps), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
         "-movflags", "+faststart", dst + ".part.mp4"])
    os.replace(dst + ".part.mp4", dst)
    return total


def encode_voice(P: Project, R, pieces, fps, cfg):
    cc = cfg["cut"]
    SR = 48000
    src = P.path("cache/audio48k.wav")
    parts = []
    os.makedirs(os.path.join(R, "build", "segs"), exist_ok=True)
    for i, (a, b, *_) in enumerate(pieces):
        n = round((b - a) * fps) * SR // round(fps) if float(fps).is_integer() else round((b - a) * SR)
        d = n / SR
        f = cc["join_fade"]
        p = os.path.join(R, "build", "segs", f"v{i:02d}.wav")
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
             f"atrim=start_sample={round(a * SR)}:end_sample={round(a * SR) + n},asetpts=N/SR/TB,apad=whole_len={n},"
             f"afade=t=in:d={f},afade=t=out:st={d - f:.6f}:d={f}", "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s24le", p], quiet=True)
        parts.append(p)
    lst = os.path.join(R, "build", "segs", "v.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    raw = os.path.join(R, "build", "voice_raw.wav")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c:a", "pcm_s24le", raw], quiet=True)
    import json
    lufs = cc["voice_lufs"]
    import subprocess
    m = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", raw, "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    j = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-af",
         f"loudnorm=I={lufs}:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
         f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true,aresample=48000",
         "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", os.path.join(R, "assets", "voice.wav")], quiet=True)


def edit_maps(toks, pieces, subs, fps):
    edl, acc = [], 0
    for i, (a, b, w0, w1) in enumerate(pieces):
        n = round((b - a) * fps)
        edl.append({"i": i, "a": round(a, 4), "b": round(b, 4), "start": round(acc / fps, 4), "end": round((acc + n) / fps, 4),
                    "frames": n, "w0": w0, "w1": w1})
        acc += n
    acc = 0
    for s in subs:
        s["start"] = round(acc / fps, 4)
        acc += s["frames"]
        s["end"] = round(acc / fps, 4)
    words = []
    for p in edl:
        for t in toks[p["w0"]:p["w1"] + 1]:
            s = round(t["s"] - p["a"] + p["start"], 3)
            e = round(min(t["e"], p["b"]) - p["a"] + p["start"], 3)
            words.append({"i": t["i"], "w": t["w"], "s": max(p["start"], s), "e": max(s + 0.02, e), "p": t.get("p", 1.0)})
    return edl, words


def src_time(edl, t):
    for p in edl:
        if p["start"] - 1e-6 <= t < p["end"] + 1e-6:
            return p["a"] + (t - p["start"])
    return None


def plate_face(face, subs, fps_face, total_s, move_seconds):
    """face_src.json -> build/face.json: plate pixels, edit seconds (Ghost Editor's face.json rows)"""
    samples = face["samples"]
    by_t = {round(s[0], 2): s for s in samples}
    step = 1.0 / fps_face
    rows, t = [], 0.0
    while t < total_s:
        sub = next((s for s in subs if s["start"] - 1e-6 <= t < s["end"]), None)
        if sub is None:
            break
        ts = sub["a"] + (t - sub["start"])
        k = round(round(ts / step) * step, 2)
        s = by_t.get(k)
        if s is None or s[1] is None:
            rows.append([round(t, 3), None])
        else:
            cx = rf_.x_at(sub["keys"], ts)
            x0, sx, sy = cx - sub["cw"] / 2, 1080 / sub["cw"], 1920 / sub["ch"]
            X = lambda v: round(min(1080, max(0, (v - x0) * sx)))  # noqa: E731
            Y = lambda v: round(min(1920, max(0, (v - sub["y"]) * sy)))  # noqa: E731
            rows.append([round(t, 3), Y(s[1]), Y(s[2]), X(s[3]), X(s[4]), Y(s[5]), Y(s[6])])
        t += step
    return {"fps": fps_face, "w": 1080, "h": 1920, "samples": rows, "from": "reel-factory cut.py (source face track x camera path)"}


def cut(P: Project, rid, force=False):
    cfg = P.cfg
    R = P.reel_dir(rid, "project")
    os.makedirs(os.path.join(R, "assets"), exist_ok=True)
    os.makedirs(os.path.join(R, "build"), exist_ok=True)
    plan = load_json(P.reel_dir(rid, "plan.json"))
    toks = load_tokens(P)
    m = P.meta
    pr, fps = m["probe"], m["fps"]
    if file_sig(P.source) != m["source_sig"]:
        raise SystemExit("the source changed since `rf init`")
    cc = cfg["cut"]
    pieces = piece_bounds(toks, plan["segments"], fps, cc["pre_roll"], cc["post_roll"], cc.get("max_pause"))
    if cc.get("silence_db") is not None:
        n0 = len(pieces)
        pieces = trim_silences(pieces, toks, P.path("cache/audio48k.wav"), fps, cc["silence_db"], cc.get("max_pause", 0.8), cc.get("silence_keep", 0.2))
        if len(pieces) > n0:
            print(f"  trimmed {len(pieces) - n0} silence(s) Whisper had stretched a word over")
    tight = list(plan.get("framing", {}).get("tight", []))
    punches = join_punches(toks, plan["segments"], plan.get("joins"))
    segs_ = plan["segments"]
    for w0, w1 in punches:          # a join's punch-in, unless the segment before already ends on a tight shot
        k = next(i for i, sg in enumerate(segs_) if sg[0] == w0)
        prev_tight = any(t0 <= segs_[k - 1][1] <= t1 for t0, t1 in tight)
        if not prev_tight and not any(t0 <= w0 <= t1 for t0, t1 in tight):
            tight.append([w0, w1])
    if punches:
        print(f"  {len(punches)} join(s) between distant segments: framing changes across each (punch)")
    subs = shot_cuts(toks, pieces, tight, fps)
    face = load_json(P.path("analysis/face_src.json"))
    subs = camera(P, subs, face, pr, cfg)
    s = sig("cut", m["source_sig"], pieces, [(x["a"], x["b"], x["shot"], x["keys"], x["cw"], x["y"]) for x in subs], fps, cc, cfg["reframe"])
    stamp_p = os.path.join(R, "build", "cut.sig")
    fresh = not force and os.path.exists(stamp_p) and open(stamp_p).read() == s and \
        all(os.path.exists(os.path.join(R, f)) for f in ("assets/plate.mp4", "assets/voice.wav", "build/words.json", "build/face.json"))
    if fresh:
        print(f"{rid}: cut is current (cached)")
        return
    with slot("plate", cfg["render"]["plate_concurrency"]):
        total = encode_plate(P, R, subs, fps, pr, cfg)
    encode_voice(P, R, pieces, fps, cfg)
    edl, words = edit_maps(toks, pieces, subs, fps)
    save_json(os.path.join(R, "build", "edl_map.json"), {"fps": fps, "pieces": edl, "shots": subs, "source": P.source})
    save_json(os.path.join(R, "build", "tokens.edit.json"), words)
    save_json(os.path.join(R, "build", "words.json"),
              {"segments": [{"words": [{"word": w["w"], "start": w["s"], "end": w["e"], "probability": w["p"]} for w in words]}]})
    save_json(os.path.join(R, "build", "face.json"), plate_face(face, subs, face["fps"], total / fps, cfg["reframe"]["move_seconds"]))
    nf = frames(os.path.join(R, "assets", "plate.mp4"))
    hold = round(cc["tail_hold"] * fps)
    vd = float(out(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", os.path.join(R, "assets", "voice.wav")]))
    print(f"{rid}: {len(edl)} piece(s), {len(subs)} shot(s) ({sum(1 for x in subs if x['shot'] == 'tight')} tight), "
          f"{total / fps:.2f} s, plate {nf} frames (= {total} + {hold} held), voice {vd:.3f} s")
    if abs(nf - (total + hold)) > 1 or abs(vd * fps - total) > 0.6:
        raise SystemExit(f"LIP SYNC: plate {nf} frames vs cut {total} + {hold}; voice {vd * fps:.2f} frames")
    d = color_check(P.source, os.path.join(R, "assets", "plate.mp4"), subs, fps)
    print(f"  colour: plate matches the source (max mean-channel difference {d:.1f}/255)")
    open(stamp_p, "w").write(s)
