"""Zusätzliche ISO-Spuren: Konfiguration, MediaMTX-Pfade, Vorschau, Transkript, Clip-Ton und OBS-Export."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from clipit import obs_export
from clipit.config import Settings, Tracks
from clipit.inputs import Preview

sys.path.insert(0, str(Path(__file__).parent))   # Hilfsfunktion setup() aus test_settings_store

EXTRA = [{"id": "mic2", "name": "Mikro Gast", "audio_only": True, "transcribe": True, "speaker": "Anna"},
         {"id": "cam2", "name": "Kamera 2", "obs_source": "Kamera"}]


def test_tracks_assign_audio_tracks_and_validate():
    t = Tracks(extra=EXTRA)
    assert t.all() == {"facecam": "facecam", "game": "game", "guests": "guests", "mic2": "mic2", "cam2": "cam2"}
    assert [e.audio_track for e in t.extra] == [5, 6]
    assert t.audio_only("mic2") and not t.audio_only("cam2") and not t.audio_only("facecam")
    with pytest.raises(ValidationError, match="6 Audiospuren"):
        Tracks(extra=[{"id": "a1"}, {"id": "a2"}, {"id": "a3"}])
    Tracks(extra=[{"id": "a1"}, {"id": "a2"}, {"id": "a3", "audio_track": 1}])   # Spur 1 darf mehrfach
    for bad in ("facecam", "x", "Mit Leerzeichen", "all"):
        with pytest.raises(ValidationError):
            Tracks(extra=[{"id": bad}])
    with pytest.raises(ValidationError, match="doppelt"):
        Tracks(extra=[{"id": "cam2"}, {"id": "cam2"}])
    with pytest.raises(ValidationError, match="vergeben"):
        Tracks(extra=[{"id": "cam2", "audio_track": 3}])


def test_mediamtx_paths_follow_tracks(tmp_path, cfg, monkeypatch):
    from test_settings_store import setup

    from clipit import settings_store as store
    setup(tmp_path, cfg, monkeypatch)
    assert store.sync_mediamtx_paths(Tracks(extra=EXTRA))
    text = store.mediamtx_path().read_text()
    assert "\n  mic2:\n" in text and "\n  cam2:\n" in text and "\n  facecam:\n" in text
    assert not store.sync_mediamtx_paths(Tracks(extra=EXTRA))             # unverändert → nichts schreiben
    assert store.sync_mediamtx_paths(Tracks())
    assert "mic2" not in store.mediamtx_path().read_text() and "authInternalUsers" in store.mediamtx_path().read_text()


def test_audio_only_preview_has_no_video_output(tmp_path):
    cmd = Preview("mic2", "mic2", "rtmp://127.0.0.1:1935/mic2", tmp_path / "m.jpg", audio_only=True).command()
    assert str(tmp_path / "m.jpg") not in cmd and "0:v:0?" not in cmd and "pipe:1" in cmd


def test_director_transcribes_marked_extras(cfg):
    from clipit.worker import Director

    cfg.tracks = Tracks(extra=EXTRA)
    d = Director(cfg)
    assert ("mic2", "Anna") in d.tx_roles() and all(r != "cam2" for r, _ in d.tx_roles())
    assert [i["name"] for i in d.inputs.snapshot()][-2:] == ["Mikro Gast", "Kamera 2"]


def _scenes(coll):
    return {s["name"]: s for s in coll["sources"] if s["id"] == "scene"}


def test_scene_collection_mac_with_extras():
    coll = obs_export.scene_collection("192.168.0.142", "pw123456", platform="mac", codec="hevc",
                                       extra=Tracks(extra=EXTRA).extra)
    sc = _scenes(coll)
    assert {"ISO Facecam", "ISO Game", "ISO Gäste", "ISO Mikro Gast", "ISO Kamera 2", "Live – Gameplay"} <= set(sc)
    rec = {f["settings"]["key"].split("?")[0]: f["settings"] for s in sc.values() for f in s["filters"]}
    assert set(rec) == {"facecam", "game", "guests", "mic2", "cam2"}
    assert all(r["encoder"] == "apple_hevc" and r["server"] == "rtmp://192.168.0.142:1935" for r in rec.values())
    assert rec["mic2"]["audio_track"] == 5 and rec["mic2"]["resolution"] == "320x180"   # Audio-ISO: Mini-Bild
    assert rec["cam2"]["audio_track"] == 6
    kinds = {s["name"]: s["versioned_id"] for s in coll["sources"]}
    assert kinds["Kamera"] == "av_capture_input_v2" and kinds["Discord"] == "sck_audio_capture"
    assert kinds["Mikro Gast"] == "coreaudio_input_capture"            # Platzhalter für fehlende Quelle
    sync = next(s for s in coll["sources"] if s["name"] == "ClipIt Sync")
    assert sync["mixers"] & (1 << 4) and sync["mixers"] & (1 << 5)    # Sync-Piepton auch auf Spur 5 und 6
    # Szenen verweisen nur auf vorhandene Quellen
    names = {s["name"] for s in coll["sources"]}
    assert all(it["name"] in names for s in sc.values() for it in s["settings"]["items"])


def test_scene_collection_iso_only_and_windows():
    coll = obs_export.scene_collection(platform="mac", extra=Tracks(extra=EXTRA).extra, iso_only=True)
    assert all(n.startswith("ISO ") for n in _scenes(coll)) and coll["current_scene"].startswith("ISO ")
    assert "Pause-Text" not in {s["name"] for s in coll["sources"]}
    win = obs_export.scene_collection(platform="windows")
    assert {f["settings"]["encoder"] for s in _scenes(win).values() for f in s["filters"]} == {"nvenc"}
    with pytest.raises(ValueError):
        obs_export.scene_collection(platform="windows", codec="hevc")


def test_export_endpoint_iso_only(tmp_path, cfg, monkeypatch):
    from test_settings_store import setup

    from clipit import settings_store as store
    cfg.tracks = Tracks(extra=EXTRA)
    _, c, _ = setup(tmp_path, cfg, monkeypatch)
    store.set_mediamtx_password("geheim123")
    r = c.get("/api/obs/export?canvas=1080&platform=mac&codec=hevc&iso=1")
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    coll = json.loads(z.read("ClipIt-ISO-Szenen-1080p.json"))
    assert "ISO Mikro Gast" in _scenes(coll) and not any(n.startswith("ClipIt-Profil") for n in z.namelist())
    assert c.get("/api/obs/export?platform=windows&codec=hevc").status_code == 400
    assert Settings.model_validate(cfg.model_dump()).tracks.extra[0].id == "mic2"


def test_core_isos_editable():
    from clipit.config import Settings
    t = Tracks()
    assert t.core["facecam"].speaker == "Tobias" and t.core["guests"].transcribe and not t.core["game"].transcribe
    t = Tracks(core={"facecam": {"name": "Cam", "speaker": "Tobi", "volume": 1.5},
                     "guests": {"speaker": "", "mix": False}, "unbekannt": {"name": "x"}})
    assert set(t.core) == {"facecam", "game", "guests"}
    assert t.core["guests"].speaker == "Gäste"          # leer → Standard
    assert t.main_speaker == "Tobi"
    info = {i["role"]: i for i in t.info()}
    assert info["facecam"]["name"] == "Cam" and info["facecam"]["audio_track"] == 2 and info["facecam"]["core"]
    with pytest.raises(ValidationError, match="mehrfach"):
        Tracks(core={"guests": {"speaker": "Tobias"}})
    Tracks(core={"game": {"speaker": "Tobias"}})       # nicht transkribiert → egal
    s = Settings(tracks=t.model_dump())
    assert s.render.main_speaker == "Tobi" and s.render.core_mix["facecam"] == 1.5 and s.render.core_muted == ["guests"]
    assert "main_speaker" not in s.render.model_dump() and "core" in s.tracks.model_dump()


def test_worker_tx_roles_follow_core():
    from types import SimpleNamespace
    from clipit.worker import Director
    cfg = SimpleNamespace(tracks=Tracks(core={"game": {"transcribe": True}, "guests": {"transcribe": False}},
                                        extra=[{"id": "mic2", "transcribe": True, "speaker": "Anna"}]))
    assert Director.tx_roles(SimpleNamespace(cfg=cfg)) == [("facecam", "Tobias"), ("game", "Game"), ("mic2", "Anna")]


def test_guests_audio_only_is_switchable(cfg):
    from clipit.config import Tracks
    from clipit.worker import Director

    assert Tracks().core["guests"].audio_only is True          # Standard: Discord liefert nur Ton
    d = Director(cfg)
    assert "guests" not in d.video_roles()
    cfg.tracks.core["guests"].audio_only = False                # z. B. Gäste-Kameras als Bild
    assert "guests" in d.video_roles()
