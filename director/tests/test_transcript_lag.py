"""Rückstand des Live-Transkripts: gemessen an fertig transkribierten Segmenten, nicht am letzten Wort."""
import time

from clipit.worker import Director


def test_transcript_lag_measures_processed_segments_not_words(cfg):
    d = Director(cfg)
    now = time.time()
    fc, gu = d.tracks["facecam"], d.tracks["guests"]
    # Facecam: bis vor 12 s fertig, ein Segment wartet; Gäste: bis vor 25 s fertig
    for i, (a, b) in enumerate([(now - 42, now - 32), (now - 32, now - 22), (now - 22, now - 12), (now - 12, now - 2)]):
        d.db.add_segment(f"/f{i}.mp4", fc, "s1", a, b)
        if b <= now - 12:
            d.db.mark_segment(f"/f{i}.mp4", "transcribed")
    d.db.add_segment("/g0.mp4", gu, "s1", now - 35, now - 25)
    d.db.mark_segment("/g0.mp4", "transcribed")
    d.db.add_segment("/g1.mp4", gu, "s1", now - 25, now - 15)
    st = d.transcript_state("s1")
    assert 11 < st["tracks"]["facecam"]["lag_s"] < 14 and st["tracks"]["facecam"]["waiting"] == 1
    assert 24 < st["tracks"]["guests"]["lag_s"] < 27
    assert st["lag_s"] == st["tracks"]["guests"]["lag_s"]   # die langsamste Spur zählt
    assert st["waiting"] == 2
    assert st["last_word_s"] is None                         # Stille ist kein Rückstand
    assert "transcript" in d.status()                       # Status baut ohne Fehler


def test_stale_track_is_ignored(cfg):
    d = Director(cfg)
    now = time.time()
    d.db.add_segment("/old.mp4", d.tracks["guests"], "s1", now - 600, now - 590)
    assert d.transcript_state("s1")["lag_s"] is None
