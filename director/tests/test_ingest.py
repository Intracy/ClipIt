import time

import numpy as np

from clipit.ingest.segments import parse_start, scan_track
from clipit.ingest.sync import tone_onset
from clipit.signals.voice import VoiceTrigger
from clipit.models import Word

from .conftest import make_segments, seg_name


def test_parse_start_roundtrip():
    t = 1_765_000_000.25
    assert abs(parse_start(seg_name(t)) - t) < 1e-3


def test_scan_track_open_and_closed(tmp_path):
    t0 = time.time() - 100
    make_segments(tmp_path, "facecam", t0, 3, "320x180", seg_s=2)
    segs = scan_track(tmp_path, "facecam", stale_s=10_000)
    assert len(segs) == 3
    assert segs[0].t1 == segs[1].t0 and segs[-1].t1 is None
    segs = scan_track(tmp_path, "facecam", stale_s=0)
    assert segs[-1].t1 is not None and abs(segs[-1].t1 - segs[-1].t0 - 2) < 0.2


def test_tone_onset():
    rate = 16000
    sig = np.random.default_rng(0).normal(0, 0.01, rate * 3).astype(np.float32)
    t = np.arange(int(0.1 * rate)) / rate
    start = int(1.25 * rate)
    sig[start:start + len(t)] += 0.5 * np.sin(2 * np.pi * 1000 * t).astype(np.float32)
    assert abs(tone_onset(sig, rate) - 1.25) < 0.011


def test_voice_trigger_cooldown():
    v = VoiceTrigger(["clip das"], cooldown_s=20)
    ws = [Word(t0=1, t1=1.2, text="Clip"), Word(t0=1.3, t1=1.5, text="das!"),
          Word(t0=5, t1=5.2, text="clip"), Word(t0=5.3, t1=5.5, text="das")]
    assert v.check(ws) == [1.5]
    assert v.check([Word(t0=30, t1=30.2, text='clip'), Word(t0=30.3, t1=30.5, text='das')]) == [30.5]
