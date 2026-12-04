"""Synthetischer Durchlauf: Segmente einlesen, Clip mit Cold Open rendern, prüfen, freigeben, archivieren."""
import asyncio
import time
from pathlib import Path

from fastapi.testclient import TestClient

from clipit import media
from clipit.models import CaptionWord, Layout, Range, Recipe, Status
from clipit.resolve.export import export
from clipit.worker import Director

from .conftest import make_segments


def setup_stream(cfg, beep_at=None):
    t0 = time.time() - 300
    root = cfg.paths.path("recordings")
    make_segments(root, "facecam", t0, 4, "1280x720", beep_at=beep_at)
    make_segments(root, "game", t0 + 0.3, 4, "1920x1080", audio_hz=220,
                  beep_at=None if beep_at is None else beep_at - 0.3 + 0.2)
    d = Director(cfg)
    assert d.scan_once(stale=0) == 8
    return d, t0


def test_render_split_with_cold_open(cfg):
    d, t0 = setup_stream(cfg)
    sid = d.db.streams()[0]["id"]
    words = [CaptionWord(t0=t0 + 12 + i * 0.5, t1=t0 + 12.4 + i * 0.5, text=w)
             for i, w in enumerate("was ist denn hier los leute".split())]
    r = Recipe(stream_id=sid, main=Range(start=t0 + 8, end=t0 + 26), cold_open=Range(start=t0 + 20, end=t0 + 22),
               layout=Layout.split, title="Test", hook_text="Wartet ab", captions=words)
    d.db.save_clip(r)
    asyncio.run(d.render_clip(r))
    r = d.db.clip(r.id)
    assert r.status == Status.ready, r.qa
    assert media.video_size(r.output) == (1080, 1920)
    assert abs(media.duration(r.output) - 20) < 0.3
    assert Path(r.thumbnail).exists()
    assert abs(r.qa["lufs"] + 14) < 2.5

    approved = asyncio.run(d.approve(r.id))
    assert approved.status == Status.approved
    assert any(cfg.paths.path("ready").rglob("*.mp4"))

    # Resolve-Export: ProRes-Schnitte und Untertitel mit Alpha
    manifest = export(r, d.sources(sid, r.span()), cfg.render, cfg.paths.path("work") / "resolve")
    assert manifest.exists()
    assert media.probe(manifest.parent / "captions_alpha.mov")["streams"][0]["pix_fmt"].startswith("yuva")

    # Archiv erst nach Streamende
    d.db.end_stream(sid, t0 + 40)
    cfg.paths.path("archive").mkdir(parents=True, exist_ok=True)
    dest = asyncio.run(d.archive(sid))
    sums = (Path(dest) / "SHA256SUMS").read_text()
    # je Spur eine zusammengefügte Datei statt 8 Einzelsegmente, dazu Clip und stream.json
    assert "spuren/facecam.mp4" in sums and "spuren/game.mp4" in sums and "stream.json" in sums
    assert not list(Path(dest).rglob("segments"))
    assert abs(media.duration(Path(dest) / "spuren" / "facecam.mp4") - 40) < 1.5
    assert not list(cfg.paths.path("recordings").rglob("*.mp4"))


def test_sync_measurement(cfg):
    d, t0 = setup_stream(cfg, beep_at=11.0)
    sid = d.db.streams()[0]["id"]
    corr = d.measure_sync(sid, t0 + 10)
    # Game-Spur liegt 0,2 s hinter der Facecam -> Korrektur −0,2 s
    assert abs(corr["game"] + 0.2) < 0.03


def test_api_pin_and_trigger(cfg):
    from clipit.api.app import create_app

    cfg.server.pin = "1234"
    cfg.server.trigger_key = "k3y"
    d = Director(cfg)
    d.run = lambda: asyncio.sleep(0)  # Hintergrundschleifen im Test aus
    app = create_app(cfg, d)
    c = TestClient(app, client=("192.168.1.20", 5000))
    assert c.get("/api/clips").status_code == 401
    assert c.post("/api/login", json={"pin": "0000"}).status_code == 401
    assert c.get("/api/trigger/deck?key=k3y").status_code == 200
    assert c.post("/api/login", json={"pin": "1234"}).status_code == 200
    assert c.get("/api/clips").status_code == 200
    assert "pin" not in c.get("/api/config").json()["server"]
    local = TestClient(app, client=("127.0.0.1", 5000))
    assert local.get("/api/status").json()["stage"]
