import json

from clipit.obs_export import T1, T2, T3, T4, scene_collection, write


def test_collection_structure_and_routing():
    d = scene_collection("10.0.0.5", "geheim", (2560, 1440))
    by = {s["name"]: s for s in d["sources"]}
    names = [s["name"] for s in d["sources"]]
    assert len(names) == len(set(names))
    uuids = {s["uuid"] for s in d["sources"]}
    for scene in (s for s in d["sources"] if s["id"] == "scene"):
        for it in scene["settings"]["items"]:
            assert it["source_uuid"] in uuids and it["name"] in by
    assert by["Mikrofon"]["mixers"] == T1 | T2
    assert by["Spiel"]["mixers"] == T1 | T3
    assert by["Discord"]["mixers"] == T1 | T4
    assert by["ClipIt Sync"]["mixers"] == T2 | T3 | T4  # nie auf dem Stream-Mix
    for scene, path, track in (("ISO Facecam", "facecam", 2), ("ISO Game", "game", 3), ("ISO Gäste", "guests", 4)):
        f = by[scene]["filters"][0]["settings"]
        assert f["server"] == "rtmp://10.0.0.5:1935" and f["key"] == f"{path}?user=clipit&pass=geheim"
        assert f["stream_mode"] == 2 and f["record_mode"] == 0 and f["keyint_sec"] == 1
        assert not f["different_audio"] and f["audio_track"] == track   # Ton aus der ISO-Szene selbst
        assert "ClipIt Sync" in [i["name"] for i in by[scene]["settings"]["items"]]
    assert [s["name"] for s in d["scene_order"]][0] == "Live – Gameplay"


def test_write_files(tmp_path):
    files = write(tmp_path, "10.0.0.5", "pw", (1920, 1080), "C:/ClipIt/clipit-sync.mp4")
    assert json.loads(files[0].read_text())["name"] == "ClipIt 1080p"
    ini = (tmp_path / "ClipIt-Profil-1080p" / "basic.ini").read_text()
    assert "RecTracks=15" in ini and "FPSCommon=60" in ini and "BaseCX=1920" in ini
