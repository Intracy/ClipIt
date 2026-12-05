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


def test_combine_track_compresses_video(tmp_path):
    """Archiv: Bild wird web-tauglich neu kodiert (max. 1080p30), Ton kopiert, Länge bleibt."""
    import pytest
    from clipit import media
    from clipit.archive import _probe_segment, combine_track
    from clipit.config import ArchiveCfg
    if not media.has_encoder("aac"):
        pytest.skip("FFmpeg ohne AAC")
    segs = []
    for i in range(2):
        p = tmp_path / f"s{i}.mp4"
        media.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=60:d=2",
                   "-f", "lavfi", "-i", "sine=f=440:d=2", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "20M",
                   "-c:a", "aac", "-shortest", str(p)], 120)
        segs.append({"path": str(p), "t0": 100 + i * 2})
    out = combine_track(segs, "game", tmp_path / "spuren", tmp_path, ArchiveCfg(max_height=720, fps=30))
    assert len(out) == 1 and out[0]["compressed"]
    f = tmp_path / "spuren" / "game.mp4"
    info = _probe_segment(f)
    v = next(x for x in info["sig"] if x[0] == "v")
    assert v[3] == 720 and abs(info["duration"] - 4) < 0.3 and any(x[0] == "a" for x in info["sig"])
    assert f.stat().st_size < sum((tmp_path / f"s{i}.mp4").stat().st_size for i in range(2))
    # verlustfrei, wenn abgeschaltet
    out = combine_track(segs, "facecam", tmp_path / "spuren", tmp_path, ArchiveCfg(compress=False))
    assert not out[0]["compressed"]
