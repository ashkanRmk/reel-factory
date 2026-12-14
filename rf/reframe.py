"""Face-aware 9:16 reframing of a landscape (or any) source: a virtual locked-off camera.

The camera holds still while the face stays inside a dead zone and makes a slow eased move (smoothstep) only when the
face settles somewhere else, so the picture never "follows" small head movements. A cut between pieces is a real cut,
so every piece (and every wide/tight shot inside it) gets its own path.

Pure functions on face samples (Ghost Editor face_track.py rows in source pixels):
    [t, top, bottom, left, right, eyes_y, mouth_y] | [t, None]
"""
from __future__ import annotations

import statistics

OUT_W, OUT_H = 1080, 1920


def crop_size(src_w, src_h, zoom=1.0):
    """the 9:16 window in source pixels for a framing: wide = the full height; tight = `zoom` times closer (never closer
    than 1:1 source pixels for a 1080x1920 output, so a 4K source is never upscaled)"""
    h = src_h / zoom
    h = max(h, min(src_h, OUT_H))
    w = h * 9 / 16
    if w > src_w:
        w, h = src_w, src_w * 16 / 9
    return int(w) // 2 * 2, int(h) // 2 * 2


def face_track(samples, a, b):
    """(t, cx, eyes_y, face_h) of the samples with a face in [a, b]"""
    out = []
    for s in samples:
        if s[1] is None or len(s) < 7 or not (a - 0.3 <= s[0] <= b + 0.3):
            continue
        out.append((s[0], (s[3] + s[4]) / 2, s[5], s[2] - s[1]))
    return out


def median_filter(vals, k):
    if k <= 1:
        return list(vals)
    h = k // 2
    return [statistics.median(vals[max(0, i - h):i + h + 1]) for i in range(len(vals))]


def smoothstep(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def segments_between(a, b, cuts):
    """[a, b] split at the source's own hard cuts (an edited source cuts between framings / angles)"""
    pts = [a] + [c for c in sorted(cuts) if a + 0.05 < c < b - 0.05] + [b]
    return list(zip(pts, pts[1:]))


def holds(ts, xs, band, min_hold):
    """greedy locked-off holds: one hold lasts while the face's whole range of motion fits in +-band of a single
    position (so a speaker who sways never moves the camera); -> [(t_start, t_end, x)]"""
    out, i = [], 0
    while i < len(ts):
        lo = hi = xs[i]
        j = i
        while j + 1 < len(ts):
            nlo, nhi = min(lo, xs[j + 1]), max(hi, xs[j + 1])
            if nhi - nlo > 2 * band and ts[j] - ts[i] >= min_hold:
                break
            lo, hi, j = nlo, nhi, j + 1
        out.append([ts[i], ts[j], (lo + hi) / 2])
        i = j + 1
    k = 0
    while k < len(out) - 1:  # a short hold never stands alone: fold it into its neighbour
        if out[k + 1][1] - out[k + 1][0] < min_hold:
            out[k][1] = out[k + 1][1]
            del out[k + 1]
        else:
            k += 1
    return out


def plan_path(track, a, b, cw, src_w, fps_face=5.0, smooth_window=1.2, dead_zone=0.25, move_seconds=1.0, min_hold=4.0,
              cuts=(), settle=None):
    """camera centre x over [a, b] (source seconds) -> keyframes [(t, x, m)]: from t the camera holds x, reached by an
    eased move of m seconds that ENDS at t (m = 0: a jump, used only on the source's own hard cuts, where a jump is
    invisible). Between cuts the camera is locked off: a hold keeps the face centre within +-dead_zone x crop width of
    the frame centre for its whole duration; the camera moves only when the face leaves that range. x is clamped so
    the window stays inside the frame."""
    lo, hi = cw / 2, src_w - cw / 2
    clamp = lambda x: min(hi, max(lo, x))  # noqa: E731
    keys = []
    for sa, sb in segments_between(a, b, cuts):
        tr = [(t, x) for t, x, *_ in track if sa - 0.1 <= t <= sb + 0.1]
        if not tr:
            keys.append((round(sa, 3), round(keys[-1][1] if keys else clamp(src_w / 2), 1), 0.0))
            continue
        xs = median_filter([x for _, x in tr], max(1, int(round(smooth_window * fps_face)) | 1))
        ts = [t for t, _ in tr]
        hs = holds(ts, xs, dead_zone * cw, min_hold)
        keys.append((round(sa, 3), round(clamp(hs[0][2]), 1), 0.0))
        for t0, _, x in hs[1:]:
            t_end = max(t0 + move_seconds * 0.5, keys[-1][0] + move_seconds + 0.2)
            if abs(clamp(x) - keys[-1][1]) >= 2 and t_end < sb - 0.3:
                keys.append((round(t_end, 3), round(clamp(x), 1), move_seconds))
    return keys


def x_at(keys, t, move_seconds=None):
    """the camera x at time t on a path from plan_path"""
    x = keys[0][1]
    for k in range(1, len(keys)):
        t1, x1, m = keys[k][0], keys[k][1], keys[k][2] if len(keys[k]) > 2 else (move_seconds or 1.0)
        if m <= 0:
            if t >= t1:
                x = x1
                continue
            break
        t0 = t1 - m
        if t <= t0:
            break
        x = keys[k - 1][1] + (x1 - keys[k - 1][1]) * smoothstep((t - t0) / m) if t < t1 else x1
    return x


def ffmpeg_x_expr(keys, offset, cw):
    """an ffmpeg crop `x` expression of the frame time `t` (piece-local seconds; source time = t + offset): the path as
    a flat chain x = x0 + sum_k step_k(t), a jump (gte) for a cut key, a smoothstep for a move"""
    terms = [f"{keys[0][1]:.2f}"]
    for k in range(1, len(keys)):
        t1, x1, m = keys[k][0] - offset, keys[k][1], keys[k][2]
        dx = x1 - keys[k - 1][1]
        if abs(dx) < 0.01:
            continue
        if m <= 0:
            terms.append(f"({dx:.2f})*gte(t,{t1 - 0.001:.4f})")
        else:
            u = f"min(1,max(0,(t-{t1 - m:.4f})/{m:.4f}))"
            terms.append(f"({dx:.2f})*{u}*{u}*(3-2*{u})")
    return f"({'+'.join(terms)})-{cw / 2:.2f}"


def eyes_top(track, ch, src_h, eyes_frac):
    """the window's top edge for a tight framing: the median eyes line at `eyes_frac` of the window height"""
    if ch >= src_h or not track:
        return 0
    ey = statistics.median([e for _, _, e, _ in track])
    return int(min(src_h - ch, max(0, ey - eyes_frac * ch))) // 2 * 2
