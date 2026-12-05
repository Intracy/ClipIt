"""Archiv: Aufnahmen (Rohmaterial) eines Streams löschen – Clips und Transkript bleiben."""
import pytest

from clipit.archive import ArchiveError, delete_recordings, recordings
from clipit.db import DB


def setup(cfg, archived=True, ended=True):
    db = DB(cfg.paths.path("db"))
    sid = db.stream_for(1000.0, 60)
    rec = cfg.paths.path("recordings") / "facecam"
    rec.mkdir(parents=True, exist_ok=True)
    seg = rec / "a.mp4"
    seg.write_bytes(b"x" * 1000)
    db.add_segment(str(seg), "facecam", sid, 1000.0, 1010.0)
    if ended:
        db.end_stream(sid, 1010.0)
    dest = cfg.paths.path("archive") / sid[:4] / sid
    (dest / "spuren").mkdir(parents=True)
    (dest / "clips").mkdir()
    (dest / "spuren" / "facecam.mp4").write_bytes(b"y" * 5000)
    (dest / "clips" / "c1.mp4").write_bytes(b"z" * 10)
    (dest / "stream.json").write_text("{}")
    (dest / "SHA256SUMS").write_text("aa  clips/c1.mp4\nbb  spuren/facecam.mp4\ncc  stream.json\n")
    if archived:
        db.mark_archived(sid)
    return db, sid, seg, dest


def test_delete_recordings_keeps_clips_and_transcript(cfg):
    db, sid, seg, dest = setup(cfg)
    info = recordings(db, cfg, sid)
    assert info["local_bytes"] == 1000 and info["nas_bytes"] == 5000
    r = delete_recordings(db, cfg, sid)
    assert r == {"files": 2, "bytes": 6000}
    assert not seg.exists() and not (dest / "spuren").exists()
    assert (dest / "clips" / "c1.mp4").exists() and (dest / "stream.json").exists()
    assert (dest / "SHA256SUMS").read_text() == "aa  clips/c1.mp4\ncc  stream.json\n"
    assert db.stream_segments(sid) == [] and db.get_stream(sid)["recordings_deleted"]


def test_refuses_live_stream_and_unmounted_archive(cfg, tmp_path):
    db, sid, seg, _ = setup(cfg, ended=False)
    with pytest.raises(ArchiveError, match="läuft"):
        delete_recordings(db, cfg, sid)
    assert seg.exists()
    db.end_stream(sid, 1010.0)
    cfg.paths.archive = str(tmp_path / "nicht-da")
    with pytest.raises(ArchiveError, match="eingehängt"):
        delete_recordings(db, cfg, sid)
    assert seg.exists()
