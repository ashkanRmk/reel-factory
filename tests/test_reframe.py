import math

from rf import reframe as r

CW, SRC_W = 1214, 3840


def track(fn, a=0.0, b=40.0, fps=5.0):
    n = int((b - a) * fps)
    return [(a + k / fps, fn(a + k / fps), 0, 0) for k in range(n + 1)]


def test_crop_size_never_upscales():
    assert r.crop_size(3840, 2160) == (1214, 2160)
    assert r.crop_size(3840, 2160, 1.125) == (1080, 1920)
    assert r.crop_size(3840, 2160, 2.0) == (1080, 1920)   # 1:1 pixels at most


def test_a_swaying_speaker_gets_one_locked_off_hold():
    sway = 0.2 * CW   # ±121 px: inside the ±25 % band
    keys = r.plan_path(track(lambda t: 1900 + sway * math.sin(t)), 0, 40, CW, SRC_W)
    assert len(keys) == 1
    assert abs(keys[0][1] - 1900) < 30


def test_a_real_move_gets_one_eased_move_after_min_hold():
    keys = r.plan_path(track(lambda t: 1500 if t < 20 else 2300), 0, 40, CW, SRC_W, min_hold=4.0)
    assert len(keys) == 2
    t1, x1, m = keys[1]
    assert abs(x1 - 2300) < 1 and m == 1.0
    assert 19.5 < t1 < 22


def test_hard_cut_jumps_instead_of_moving():
    keys = r.plan_path(track(lambda t: 1500 if t < 20 else 2300), 0, 40, CW, SRC_W, cuts=[20.0])
    assert keys[1][0] == 20.0 and keys[1][2] == 0.0


def test_window_stays_inside_the_frame():
    keys = r.plan_path(track(lambda t: 100), 0, 10, CW, SRC_W)
    assert keys[0][1] == CW / 2


def test_x_at_follows_smoothstep_and_holds():
    keys = [(0.0, 1000.0, 0.0), (10.0, 2000.0, 1.0)]
    assert r.x_at(keys, 5) == 1000
    assert r.x_at(keys, 9.5) == 1500
    assert r.x_at(keys, 12) == 2000


def test_ffmpeg_expression_matches_x_at():
    keys = [(0.0, 1000.0, 0.0), (6.0, 1600.0, 1.0), (12.0, 1200.0, 0.0), (20.0, 1900.0, 1.0)]
    off = 0.0
    expr = r.ffmpeg_x_expr(keys, off, CW)

    def gte(a, b):
        return 1.0 if a >= b else 0.0

    for t in [0, 5.2, 5.5, 5.9, 6.0, 11.99, 12.0, 19.3, 25]:
        got = eval(expr, {"min": min, "max": max, "gte": gte, "t": t})
        assert abs(got - (r.x_at(keys, t + off) - CW / 2)) < 0.05, t


def test_holds_fold_short_holds():
    ts = [k / 5 for k in range(100)]
    xs = [1000 if t < 10 else (2000 if t < 11 else 1000) for t in ts]   # a 1 s excursion
    hs = r.holds(ts, xs, 100, 4.0)
    assert all(h[1] - h[0] >= 4.0 or h is hs[-1] for h in hs)
