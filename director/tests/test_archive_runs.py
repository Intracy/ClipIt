from clipit.archive import plan_runs

V = (("v", "h264", 1920, 1080, "yuv420p"), ("a", "aac", "48000", 2))


def seg(t0, dur=10.0, sig=V):
    return {"path": f"/x/{t0}.mp4", "t0": t0, "duration": dur, "sig": sig}


def test_continuous_segments_make_one_file():
    runs = plan_runs([seg(100 + i * 10) for i in range(360)])   # eine Stunde
    assert len(runs) == 1 and len(runs[0]) == 360


def test_gap_and_format_change_start_new_file():
    segs = [seg(100), seg(110), seg(125), seg(135, sig=(("v", "h264", 2560, 1440, "yuv420p"),) + V[1:])]
    runs = plan_runs(segs)
    assert [len(r) for r in runs] == [2, 1, 1]


def test_small_jitter_is_not_a_gap():
    assert len(plan_runs([seg(100, 9.98), seg(110.3), seg(120.2)])) == 1
