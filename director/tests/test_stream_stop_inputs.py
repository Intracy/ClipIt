import asyncio
import time

import numpy as np

from clipit.inputs import Levels
from clipit.ingest.segments import parse_start
from clipit.worker import Director


def test_levels_dbfs_and_clip():
    lv = Levels()
    t = np.arange(1600) / 16000
    half = (np.sin(2 * np.pi * 1000 * t) * 0.5 * 32767).astype(np.int16)
    lv.update(np.stack([half, np.zeros_like(half)], axis=1), time.time())
    assert abs(lv.peak[0] - (-6.0)) < 0.2 and abs(lv.rms[0] - (-9.0)) < 0.2
    assert lv.rms[1] == -60.0 and not lv.as_dict(time.time())["clip"]
    full = (np.sin(2 * np.pi * 1000 * t) * 32767).astype(np.int16)
    lv.update(np.stack([full, full], axis=1), time.time())
    assert lv.as_dict(time.time())["clip"] and lv.hold[0] > -0.2


def test_segment_names_with_timezone():
    assert parse_start("2026-03-29_02-30-00-000000+0100.mp4") == parse_start("2026-03-29_01-30-00-000000Z.mp4")
    assert parse_start("2026-10-25_02-30-00-000000+0200.mp4") + 3600 == parse_start("2026-10-25_02-30-00-000000+0100.mp4")


def test_restart_in_same_minute_gets_new_stream(db):
    t = 1_800_000_000.0
    a = db.stream_for(t, 90)
    db.end_stream(a, t + 5)
    b = db.stream_for(t + 20, 90)
    assert b != a and b.startswith(a)


def test_obs_stop_ends_stream(cfg):
    d = Director(cfg)
    sid = d.db.stream_for(time.time() - 60, 90)
    d.db.add_segment("/x/facecam/a.mp4", "facecam", sid, time.time() - 60, time.time() - 50)
    kicked, finals = [], []

    async def kick():
        kicked.append(1)
        return ["facecam", "game"]

    async def final(s):
        finals.append(s)

    d.inputs.kick_publishers = kick
    d.final_pass = final

    async def run():
        orig = asyncio.sleep
        async def fast(s, *a, **k):  # Wartezeiten im Test überspringen
            await orig(0)
        asyncio.sleep = fast
        try:
            await d.stream_stopped()
            await orig(0.05)
        finally:
            asyncio.sleep = orig

    asyncio.run(run())
    assert kicked and finals == [sid] and d.db.get_stream(sid)["ended"] is not None and d.sid() is None
    cfg.stream.stop_with_obs = False  # abgeschaltet: nichts passiert
    sid2 = d.db.stream_for(time.time(), 90)
    asyncio.run(d.stream_stopped())
    assert d.db.get_stream(sid2)["ended"] is None


def test_preview_command_handles_tv_range_and_existing_jpg(tmp_path):
    """Regression: FFmpeg ≥ 9 lehnt TV-Range-YUV für MJPEG ab, und ein vorhandenes Bild ließ FFmpeg nachfragen –
    beides ließ den Vorschau-Prozess sofort sterben (Vorschau eingefroren)."""
    import subprocess

    from clipit import media
    from clipit.inputs import Preview

    src = tmp_path / "tv.mp4"
    subprocess.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3",
                    "-f", "lavfi", "-i", "sine=f=440:r=48000:d=3", "-c:v", "libx264", "-g", "30",
                    "-pix_fmt", "yuv420p", "-color_range", "tv", "-c:a", "aac", "-shortest", str(src)], check=True)
    jpg = tmp_path / "preview" / "cam.jpg"
    jpg.parent.mkdir()
    jpg.write_bytes(b"alt")                      # Bild vom letzten Lauf liegt schon da
    pv = Preview("facecam", "facecam", str(src), jpg)
    r = subprocess.run(pv.command(), capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode(errors="ignore")[-400:]
    assert jpg.read_bytes()[:2] == b"\xff\xd8"     # neues JPEG statt des alten Inhalts
    assert len(r.stdout) >= 2 * 16000 * 2 * 2     # ≥ 2 s Stereo-PCM für die Pegel


def test_preview_command_requests_hevc_over_rtmp(tmp_path):
    """Regression: Ohne Enhanced-RTMP-Codecliste verwirft MediaMTX H.265 für den Leser – Vorschau ohne Bild."""
    from clipit.inputs import Preview

    cmd = Preview("game", "game", "rtmp://127.0.0.1:1935/game", tmp_path / "g.jpg").command()
    i = cmd.index("-rtmp_enhanced_codecs")
    assert "hvc1" in cmd[i + 1] and "avc1" in cmd[i + 1] and i < cmd.index("-i")
    assert "-rtmp_enhanced_codecs" not in Preview("game", "game", str(tmp_path / "x.mp4"), tmp_path / "g.jpg").command()


def test_preview_decodes_all_frames_for_smooth_stream(tmp_path):
    """Flüssige Vorschau: nicht nur Keyframes, feste Bildrate fürs Dashboard."""
    from clipit.inputs import PREVIEW_FPS, Preview

    cmd = Preview("game", "game", "rtmp://127.0.0.1:1935/game", tmp_path / "g.jpg").command()
    assert "-skip_frame" not in cmd
    assert any(a.startswith(f"fps={PREVIEW_FPS},") for a in cmd)


def test_preview_frames_yields_each_new_jpeg_once(tmp_path):
    import asyncio
    import os

    from clipit.inputs import Preview

    jpg = tmp_path / "g.jpg"
    pv = Preview("game", "game", "x", jpg)

    async def run():
        got = []
        gen = pv.frames(poll=0.005)
        jpg.write_bytes(b"\xff\xd8eins")
        got.append(await gen.__anext__())
        jpg.write_bytes(b"\xff\xd8zwei")
        os.utime(jpg, ns=(1, jpg.stat().st_mtime_ns + 1_000_000))   # neue mtime auch bei grober Uhr
        got.append(await asyncio.wait_for(gen.__anext__(), 1))
        try:                                                          # ohne neues Bild: nichts
            await asyncio.wait_for(gen.__anext__(), 0.05)
            got.append(b"zu viel")
        except asyncio.TimeoutError:
            pass
        return got

    assert asyncio.run(run()) == [b"\xff\xd8eins", b"\xff\xd8zwei"]
