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
        self.tracks = {n: {str(t): t in (1, 2) for t in range(1, 7)} for n in self.inputs if n != "Hintergrund"}
        self.filters = {s: {f"ClipIt → {p}": {"encoder": "apple_hevc", "codec_type": 0x68766331, "profile": "main",
                                               "server": "rtmp://10.0.0.5:1935", "key": f"{p}?user=clipit&pass=pw123456",
                                               "audio_track": t, "different_audio": True, "stream_mode": 2}}
                        for s, p, t in (("ISO Facecam", "facecam", 2), ("ISO Game", "game", 3), ("ISO Gäste", "guests", 4))}
        self.log = []
        self.hidden = set()
        self.settings = {}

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
            return {"sceneItems": [{"sourceName": n, "sceneItemEnabled": (d["sceneName"], n) not in self.hidden}
                                   for n in self.scenes[d["sceneName"]]]}
        if typ == "GetSourceFilterList":
            return {"filters": [{"filterName": n, "filterKind": "source_record_filter", "filterSettings": st}
                                for n, st in self.filters.get(d["sourceName"], {}).items()]}
        if typ == "GetInputSettings":
            return {"inputSettings": self.settings.get(d["inputName"], {})}
        if typ == "GetInputAudioTracks":
            if d["inputName"] not in self.tracks:
                raise ValueError("OBS GetInputAudioTracks: The specified input does not support audio.")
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
        elif typ == "SetSceneItemEnabled":
            name = self.scenes[d["sceneName"]][d["sceneItemId"] - 1]
            self.hidden.discard((d["sceneName"], name))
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
    assert [t for t, on in obs.tracks["Mikro Gast"].items() if on] == ["1"]
    assert obs.tracks["Kamera"] == {str(t): t in (1, 2) for t in range(1, 7)}      # vorhandene: unverändert
    # Ton kommt aus der Szene, nicht mehr aus einer Audiospur
    assert all(not f["different_audio"] for fs in obs.filters.values() for f in fs.values())
    assert again == []                                                              # zweiter Lauf: nichts mehr zu tun


def test_routed_audio_moves_into_iso_scene_and_audio_only_core():
    """Szenenwechsel-Problem: Was bisher per Audiospur in die ISO kam, wird Teil der ISO-Szene."""
    obs = FakeObs()
    obs.inputs |= {"Mikrofon": "coreaudio_input_capture", "Discord": "sck_audio_capture",
                   "Desktop-Audio": "coreaudio_output_capture", "Browser": "browser_source"}
    obs.tracks["Mikrofon"] = {str(t): t in (1, 2) for t in range(1, 7)}
    obs.tracks["Discord"] = {str(t): t in (1, 4) for t in range(1, 7)}
    obs.tracks["Desktop-Audio"] = {str(t): True for t in range(1, 7)}     # OBS-Standard: nicht gezielt geroutet
    obs.tracks["Browser"] = {str(t): t in (1, 3) for t in range(1, 7)}
    obs.tracks["Spiel"] = {str(t): t in (1, 3) for t in range(1, 7)}
    obs.scenes["ISO Gäste"].append("Discord")
    obs.hidden = {("ISO Gäste", "Discord")}
    isos = Tracks(core={"game": {"audio_only": True}}).info()

    async def run():
        steps, info = await plan(obs, isos, "10.0.0.5", "pw123456")
        await apply(obs, steps)
        return steps, info, (await plan(obs, isos, "10.0.0.5", "pw123456"))[0]

    steps, info, again = asyncio.run(run())
    assert "Mikrofon" in obs.scenes["ISO Facecam"] and "Mikrofon" not in obs.scenes["ISO Game"]
    assert "Desktop-Audio" not in sum(obs.scenes.values(), [])
    assert ("ISO Gäste", "Discord") not in obs.hidden                       # ausgeblendet = stumm → eingeblendet
    assert "Browser" not in obs.scenes["ISO Game"] and any("Browser" in h for h in info["hints"])
    game = obs.filters["ISO Game"]["ClipIt → game"]
    assert game["resolution"] == "320x180" and game["bitrate"] == 150 and game["encoder"] == "apple_hevc"
    assert obs.filters["ISO Facecam"]["ClipIt → facecam"].get("resolution") != "320x180"
    assert again == []


def test_same_mic_under_other_name_is_not_added_twice():
    obs = FakeObs()
    obs.inputs |= {"Mikrofon": "coreaudio_input_capture", "Audioeingabeaufnahme": "coreaudio_input_capture"}
    obs.tracks["Mikrofon"] = {str(t): t in (1, 2) for t in range(1, 7)}
    obs.tracks["Audioeingabeaufnahme"] = {str(t): True for t in range(1, 7)}
    obs.settings = {"Mikrofon": {"device_id": "default"}, "Audioeingabeaufnahme": {}}   # beide Standardmikro
    obs.scenes["ISO Facecam"].append("Audioeingabeaufnahme")
    steps, _ = asyncio.run(plan(obs, Tracks().info(), "10.0.0.5", "pw123456"))
    assert not any("„Mikrofon“ in" in s.text for s in steps)
