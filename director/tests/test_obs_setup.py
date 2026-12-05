"""ISO-Szenen direkt in OBS anlegen – gegen ein nachgebautes OBS (obs-websocket v5)."""
import asyncio

from clipit.config import Tracks
from clipit.obs_setup import apply, plan

EXTRA = [{"id": "mic2", "name": "Mikro Gast", "audio_only": True}, {"id": "cam2", "name": "Kamera 2", "obs_source": "Kamera"}]


class FakeObs:
    """Hält Szenen, Quellen, Filter und Audiospuren wie OBS und protokolliert jede Anfrage."""

    def __init__(self):
        self.scenes = {"ISO Facecam": ["Kamera", "ClipIt Sync"], "ISO Game": ["Spiel", "ClipIt Sync"],
                       "ISO Gäste": ["Hintergrund", "ClipIt Sync"]}
        self.inputs = {"Kamera": "av_capture_input_v2", "Spiel": "syphon-input", "ClipIt Sync": "ffmpeg_source",
                       "Hintergrund": "color_source_v3"}
        self.tracks = {n: {str(t): t in (1, 2) for t in range(1, 7)} for n in self.inputs}
        self.filters = {s: {f"ClipIt → {p}": {"encoder": "apple_hevc", "codec_type": 0x68766331, "profile": "main",
                                               "server": "rtmp://10.0.0.5:1935", "key": f"{p}?user=clipit&pass=pw123456",
                                               "audio_track": t, "different_audio": True, "stream_mode": 2}}
                        for s, p, t in (("ISO Facecam", "facecam", 2), ("ISO Game", "game", 3), ("ISO Gäste", "guests", 4))}
        self.log = []

    async def req(self, typ, data=None, ok_codes=()):
        d = data or {}
        self.log.append(typ)
        if typ == "GetVersion":
            return {"obsVersion": "30.1.2", "platform": "macos"}
        if typ == "GetVideoSettings":
            return {"baseWidth": 1920, "baseHeight": 1080}
        if typ == "GetSceneList":
            return {"scenes": [{"sceneName": s} for s in self.scenes]}
        if typ == "GetInputList":
            return {"inputs": [{"inputName": n, "inputKind": k} for n, k in self.inputs.items()]}
        if typ == "GetInputKindList":
            return {"inputKinds": ["av_capture_input_v2", "coreaudio_input_capture", "color_source_v3", "ffmpeg_source"]}
        if typ == "GetSceneItemList":
            return {"sceneItems": [{"sourceName": n} for n in self.scenes[d["sceneName"]]]}
        if typ == "GetSourceFilterList":
            return {"filters": [{"filterName": n, "filterKind": "source_record_filter", "filterSettings": st}
                                for n, st in self.filters.get(d["sourceName"], {}).items()]}
        if typ == "GetInputAudioTracks":
            return {"inputAudioTracks": self.tracks[d["inputName"]]}
        if typ == "CreateScene":
            self.scenes[d["sceneName"]] = []
        elif typ == "CreateInput":
            self.inputs[d["inputName"]] = d["inputKind"]
            self.tracks[d["inputName"]] = {str(t): True for t in range(1, 7)}   # wie OBS: alle Spuren an
            self.scenes[d["sceneName"]].append(d["inputName"])
        elif typ == "CreateSceneItem":
            self.scenes[d["sceneName"]].append(d["sourceName"])
        elif typ == "GetSceneItemId":
            return {"sceneItemId": self.scenes[d["sceneName"]].index(d["sourceName"]) + 1}
        elif typ == "CreateSourceFilter":
            self.filters.setdefault(d["sourceName"], {})[d["filterName"]] = d["filterSettings"]
        elif typ == "SetSourceFilterSettings":
            self.filters[d["sourceName"]][d["filterName"]].update(d["filterSettings"])
        elif typ == "SetInputAudioTracks":
            self.tracks[d["inputName"]].update(d["inputAudioTracks"])
        return {}


def test_plan_and_apply_creates_extra_isos_without_touching_others():
    obs = FakeObs()
    isos = Tracks(extra=EXTRA).info()

    async def run():
        steps, info = await plan(obs, isos, "192.168.0.142", "pw123456")
        assert info["platform"] == "mac" and info["encoder"] == "apple_hevc"
        assert not any(r.startswith(("Create", "Set")) for r in obs.log)       # Plan liest nur
        assert not any(s.request.startswith("Remove") for s in steps)
        await apply(obs, steps)
        again, _ = await plan(obs, isos, "192.168.0.142", "pw123456")
        return steps, again

    steps, again = asyncio.run(run())
    texts = " | ".join(s.text for s in steps)
    # Kern-ISOs: nur Adresse aktualisiert (alte IP 10.0.0.5), Encoder-Einstellungen bleiben
    assert "„ClipIt → facecam“: Adresse" in texts and obs.filters["ISO Facecam"]["ClipIt → facecam"]["encoder"] == "apple_hevc"
    assert obs.filters["ISO Game"]["ClipIt → game"]["server"] == "rtmp://192.168.0.142:1935"
    # neue Szenen mit Filter, Encoder von den vorhandenen ISOs übernommen
    mic = obs.filters["ISO Mikro Gast"]["ClipIt → mic2"]
    assert mic["audio_track"] == 5 and mic["resolution"] == "320x180" and mic["encoder"] == "apple_hevc"
    assert obs.filters["ISO Kamera 2"]["ClipIt → cam2"]["audio_track"] == 6
    assert obs.scenes["ISO Kamera 2"] == ["Kamera", "ClipIt Sync"]                 # vorhandene Kamera wiederverwendet
    assert obs.inputs["Mikro Gast"] == "coreaudio_input_capture"                    # Platzhalter angelegt
    # neue Quelle nicht auf allen Spuren (sonst Ton in Facecam-/Game-/Gäste-ISO)
    assert [t for t, on in obs.tracks["Mikro Gast"].items() if on] == ["1", "5"]
    assert obs.tracks["Kamera"]["6"] and obs.tracks["Kamera"]["2"]                 # vorhandene: nur ergänzt
    assert obs.tracks["ClipIt Sync"]["5"] and obs.tracks["ClipIt Sync"]["6"]
    assert again == []                                                              # zweiter Lauf: nichts mehr zu tun
