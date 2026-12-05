"""ISO-Szenen direkt im laufenden OBS anlegen (obs-websocket v5) – ohne Szenensammlung importieren.

Zwei Schritte, damit nichts ungefragt geändert wird:
  plan()   liest OBS nur aus und liefert die Liste der Änderungen (Dashboard zeigt sie zur Bestätigung)
  apply()  führt genau diese Liste aus

Je ISO-Spur (feste und zusätzliche aus dem Setup):
  - Szene „ISO <Name>“ anlegen, falls sie fehlt
  - die OBS-Quelle hineinlegen (fehlt sie in OBS, wird ein Platzhalter angelegt: Kamera bzw. Mikrofon;
    bei Facecam/Game/Gäste nur, wenn die eingestellte Quelle in OBS existiert)
  - „ClipIt Sync“ hineinlegen (für die Sync-Messung)
  - Tonquellen, die bisher über die Audiospur der ISO (2/3/4 …) kamen, in die ISO-Szene legen
  - Source-Record-Filter „ClipIt → <pfad>“ anlegen; gibt es ihn schon, nur Adresse, Passwort, Tonquelle und
    (bei „Nur Ton“) Bildgröße/Bitrate aktualisieren – eigene Encoder-Einstellungen bleiben

Ton: Der Filter nimmt den Ton der ISO-Szene selbst auf („different_audio“ aus). Eine OBS-Audiospur enthält nur
Quellen, die gerade live (in der Programmszene) sind – mit Audiospur hätte die ISO beim Szenenwechsel den Ton der
neuen Hauptszene bekommen. Szenen-Ton dagegen mischt Source Record aus den Quellen der ISO-Szene, egal welche
Szene live ist.
Vorhandene Szenen, Quellen und Filter werden nie gelöscht.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field

from . import obs_export as ox
from .signals.obs import auth_string

SYNC = "ClipIt Sync"
BG = "ClipIt ISO-Hintergrund"
# Quellen nur mit Ton (ohne Bild) – dürfen sichtbar in jeder ISO-Szene liegen, ohne das Bild zu stören
AUDIO_KINDS = {"coreaudio_input_capture", "coreaudio_output_capture", "sck_audio_capture", "wasapi_input_capture",
               "wasapi_output_capture", "wasapi_process_output_capture", "pulse_input_capture", "pulse_output_capture",
               "alsa_input_capture", "jack_output_capture"}
# Bildgröße/Bitrate des Filters bei „Nur Ton“ bzw. wieder mit Bild
AUDIO_ONLY_VIDEO = {"bitrate": 150, "scale": True, "resolution": "320x180", "frame_rate_divisor": 30}
FULL_VIDEO = {"bitrate": 12000, "scale": True, "resolution": "1920x1080", "frame_rate_divisor": 1}


@dataclass
class Step:
    text: str                       # für Menschen, z. B. „Szene „ISO Kamera 2“ anlegen“
    request: str                    # obs-websocket-Request oder „fit“ (Quelle auf Canvas-Größe)
    data: dict = field(default_factory=dict)

    def public(self) -> dict:
        return {"text": self.text, "request": self.request}


class ObsClient:
    def __init__(self, host: str, port: int, password: str):
        self.url, self.password, self.ws = f"ws://{host}:{port}", password, None

    async def __aenter__(self) -> "ObsClient":
        import websockets

        self.ws = await websockets.connect(self.url, max_size=None, open_timeout=5)
        hello = json.loads(await self.ws.recv())
        ident: dict = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = hello["d"].get("authentication")
        if auth:
            if not self.password:
                raise ValueError("OBS verlangt ein WebSocket-Passwort – unter Setup → Streaming-PC eintragen")
            ident["authentication"] = auth_string(self.password, auth["salt"], auth["challenge"])
        await self.ws.send(json.dumps({"op": 1, "d": ident}))
        msg = json.loads(await self.ws.recv())
        if msg.get("op") != 2:
            raise ValueError("OBS hat die Anmeldung abgelehnt – WebSocket-Passwort prüfen")
        return self

    async def __aexit__(self, *exc) -> None:
        if self.ws:
            await self.ws.close()

    async def req(self, typ: str, data: dict | None = None, ok_codes: tuple[int, ...] = ()) -> dict:
        rid = uuid.uuid4().hex
        await self.ws.send(json.dumps({"op": 6, "d": {"requestType": typ, "requestId": rid, "requestData": data or {}}}))
        while True:
            m = json.loads(await self.ws.recv())
            if m.get("op") == 7 and m["d"]["requestId"] == rid:
                st = m["d"]["requestStatus"]
                if not st.get("result") and st.get("code") not in ok_codes:
                    raise ValueError(f"OBS {typ}: {st.get('comment') or st.get('code')}")
                return m["d"].get("responseData") or {}


def _platform(version: dict) -> str:
    p = (version.get("platform") or "").lower()
    return "mac" if "mac" in p or "darwin" in p else "windows"


async def plan(obs: ObsClient, isos: list[dict], mac_ip: str, password: str) -> tuple[list[Step], dict]:
    """isos: config.Tracks.info(). Liest OBS nur aus."""
    version = await obs.req("GetVersion")
    platform = _platform(version)
    video = await obs.req("GetVideoSettings")
    W, H = video.get("baseWidth", 1920), video.get("baseHeight", 1080)
    scenes = {s["sceneName"] for s in (await obs.req("GetSceneList")).get("scenes", [])}
    inputs = {i["inputName"]: i["inputKind"] for i in (await obs.req("GetInputList")).get("inputs", [])}
    kinds = set((await obs.req("GetInputKindList", {"unversioned": False})).get("inputKinds", []))

    # Encoder der vorhandenen ISO-Filter übernehmen (z. B. apple_hevc), sonst Standard der Plattform
    enc = None
    for sc in ("ISO Facecam", "ISO Game"):
        if sc in scenes:
            for f in (await obs.req("GetSourceFilterList", {"sourceName": sc})).get("filters", []):
                if f.get("filterKind") == "source_record_filter" and f["filterSettings"].get("encoder"):
                    enc = {k: f["filterSettings"][k] for k in ("encoder", "codec_type", "profile")
                           if k in f["filterSettings"]}
                    break
        if enc:
            break
    codec = "hevc" if enc and "hevc" in enc.get("encoder", "") else "h264"
    if platform == "windows":
        codec = "h264"

    steps: list[Step] = []
    created_inputs: set[str] = set()
    hints: list[str] = []
    devices: dict[str, str] = {}

    async def device(name: str) -> str:
        """Gerät bzw. App einer Tonquelle (leer = Standardgerät)."""
        if name not in devices:
            st = (await obs.req("GetInputSettings", {"inputName": name})).get("inputSettings", {})
            devices[name] = str(st.get("device_id") or st.get("application") or st.get("window") or "default")
        return devices[name]
    routed: dict[str, dict] = {}   # Tonquelle → ihre Audiospuren (bisheriges Routing per Spur 2–6)
    for name, kind in inputs.items():
        if name in (SYNC, BG):
            continue
        try:
            tr = (await obs.req("GetInputAudioTracks", {"inputName": name})).get("inputAudioTracks", {})
        except ValueError:      # Quelle ohne Ton (z. B. Kamera, Bild, Text)
            continue
        on = {int(t) for t, v in tr.items() if v}
        if on & {2, 3, 4, 5, 6} and not {2, 3, 4, 5, 6} <= on:   # alle Spuren an = OBS-Standard, nicht geroutet
            routed[name] = {"kind": kind, "tracks": on}

    def need_kind(kind: str) -> str:
        kid, ver = ox.KINDS[platform][kind]
        if (ver or kid) in kinds:
            return ver or kid
        if kid in kinds:
            return kid
        raise ValueError(f"OBS kennt den Quellentyp {ver or kid} nicht")

    for iso in isos:
        scene = f"ISO {'Facecam' if iso['role'] == 'facecam' else 'Game' if iso['role'] == 'game' else 'Gäste' if iso['role'] == 'guests' else iso['name']}"
        path, track, audio_only = iso["path"], iso["audio_track"], bool(iso.get("audio_only"))
        new_scene = scene not in scenes
        if new_scene:
            steps.append(Step(f"Szene „{scene}“ anlegen", "CreateScene", {"sceneName": scene}))
        items: set[str] = set()
        hidden: set[str] = set()
        if not new_scene:
            for i in (await obs.req("GetSceneItemList", {"sceneName": scene})).get("sceneItems", []):
                items.add(i["sourceName"])
                if i.get("sceneItemEnabled") is False:
                    hidden.add(i["sourceName"])

        def put(source: str, fit: bool) -> None:
            if source in items:
                return
            steps.append(Step(f"„{source}“ in „{scene}“ legen", "CreateSceneItem",
                              {"sceneName": scene, "sourceName": source}))
            if fit:
                steps.append(Step(f"„{source}“ auf {W}×{H} einpassen", "fit",
                                  {"sceneName": scene, "sourceName": source, "w": W, "h": H}))
            items.add(source)

        if not iso.get("core"):
            src = iso.get("obs_source") or iso["name"]
            if audio_only:
                if BG not in inputs and BG not in created_inputs:
                    steps.append(Step(f"Farbfläche „{BG}“ anlegen", "CreateInput", {
                        "sceneName": scene, "inputName": BG, "inputKind": need_kind_color(kinds),
                        "inputSettings": {"color": 0xFF0B0607, "width": W, "height": H}}))
                    created_inputs.add(BG)
                    items.add(BG)
                else:
                    put(BG, True)
            if src not in inputs and src not in created_inputs:
                kind = need_kind("mic" if audio_only else "camera")
                steps.append(Step(f"Quelle „{src}“ als Platzhalter anlegen ({'Mikrofon' if audio_only else 'Kamera'} – "
                                  "Gerät danach in OBS wählen)", "CreateInput",
                                  {"sceneName": scene, "inputName": src, "inputKind": kind,
                                   "inputSettings": {"device_id": "default"} if audio_only else {}}))
                created_inputs.add(src)
                items.add(src)
                if not audio_only:
                    steps.append(Step(f"„{src}“ auf {W}×{H} einpassen", "fit",
                                      {"sceneName": scene, "sourceName": src, "w": W, "h": H}))
            else:
                put(src, not audio_only)
        elif iso.get("obs_source") in inputs:
            # Feste ISOs: Quelle nur hineinlegen, wenn es sie in OBS gibt – keine Platzhalter und keine
            # Änderung an ihren Audiospuren (die Zuordnung 2/3/4 hat der Streamer in OBS selbst eingerichtet).
            put(iso["obs_source"], iso["role"] != "guests")
        if SYNC in inputs:
            put(SYNC, True)
        # Bisheriges Routing übernehmen: was auf der Audiospur dieser ISO lag, gehört jetzt in die Szene
        if track > 1:
            for name, r in routed.items():
                if track not in r["tracks"]:
                    continue
                if r["kind"] not in AUDIO_KINDS:
                    if name not in items:
                        hints.append(f"„{name}“ liegt auf Audiospur {track}, hat aber ein Bild – bei Bedarf selbst "
                                     f"in „{scene}“ legen (unter das Hauptbild), sonst fehlt ihr Ton in der ISO.")
                    continue
                if name in items:
                    continue
                dev = await device(name)
                twin = False
                for o in items:   # dasselbe Gerät liegt schon (unter anderem Namen) in der Szene – sonst Ton doppelt
                    if inputs.get(o) == r["kind"] and await device(o) == dev:
                        twin = True
                if twin:
                    continue
                put(name, False)
        for name in sorted(hidden & items):
            if inputs.get(name) in AUDIO_KINDS or name == SYNC:
                steps.append(Step(f"„{name}“ in „{scene}“ einblenden (ausgeblendete Quellen haben keinen Ton)",
                                  "enable", {"sceneName": scene, "sourceName": name}))

        # Source-Record-Filter
        fname = f"ClipIt → {path}"
        existing = {}
        if not new_scene:
            for f in (await obs.req("GetSourceFilterList", {"sourceName": scene})).get("filters", []):
                if f.get("filterKind") == "source_record_filter":
                    existing[f["filterName"]] = f["filterSettings"]
        conn = {"server": f"rtmp://{mac_ip}:1935", "key": f"{path}?user=clipit&pass={password}",
                "different_audio": False, "stream_mode": 2}
        if fname in existing:
            cur = existing[fname]
            what = []
            if any(cur.get(k) != conn[k] for k in ("server", "key", "stream_mode")):
                what.append("Adresse und Passwort")
            if cur.get("different_audio", False):
                what.append("Ton aus der ISO-Szene statt Audiospur")
            if audio_only and cur.get("resolution") != AUDIO_ONLY_VIDEO["resolution"]:
                conn |= AUDIO_ONLY_VIDEO
                what.append("nur Ton (Mini-Bild, 150 kbit/s)")
            elif not audio_only and iso["role"] != "guests" and cur.get("resolution") == AUDIO_ONLY_VIDEO["resolution"]:
                conn |= FULL_VIDEO
                what.append("wieder mit Bild (1080p)")
            if what:
                steps.append(Step(f"Filter „{fname}“: {', '.join(what)}", "SetSourceFilterSettings",
                                  {"sourceName": scene, "filterName": fname, "filterSettings": conn, "overlay": True}))
        else:
            if audio_only:
                f = ox.source_record(fname, mac_ip, path, password, track, 150, "320x180", divisor=30,
                                     audio_kbps=160, preset="p1", low_latency=True, platform=platform, codec=codec)
            else:
                f = ox.source_record(fname, mac_ip, path, password, track, 12000, f"{W}x{H}" if W <= 1920 else "1920x1080",
                                     platform=platform, codec=codec)
            settings = {**f["settings"], **(enc or {})}
            steps.append(Step(f"Source-Record-Filter „{fname}“ an „{scene}“ (Spur {track}, "
                              f"{'nur Ton' if audio_only else settings['encoder']})", "CreateSourceFilter",
                              {"sourceName": scene, "filterName": fname, "filterKind": "source_record_filter",
                               "filterSettings": settings}))

    # Neue Quellen: OBS schaltet sonst alle 6 Spuren ein – im Stream-Mix (Spur 1) nur Ton-Platzhalter
    # (zählt nur, wenn die Quelle auch in der Hauptszene liegt); Kamera-Platzhalter ohne Spur.
    for src in sorted(created_inputs - {BG}):   # Farbfläche hat keinen Ton
        iso = next((i for i in isos if (i.get("obs_source") or i["name"]) == src), {})
        want = {1} if iso.get("audio_only") else set()
        steps.append(Step(f"„{src}“: {'nur Audiospur 1 (Stream-Mix)' if want else 'keine Audiospur'}", "SetInputAudioTracks",
                          {"inputName": src, "inputAudioTracks": {str(t): t in want for t in range(1, 7)}}))

    info = {"platform": platform, "obs": version.get("obsVersion"), "canvas": f"{W}×{H}", "codec": codec,
            "encoder": (enc or {}).get("encoder") or ox.ENCODERS[(platform, codec)][0], "hints": hints}
    return steps, info


def need_kind_color(kinds: set[str]) -> str:
    return "color_source_v3" if "color_source_v3" in kinds else "color_source"


async def apply(obs: ObsClient, steps: list[Step]) -> list[str]:
    done = []
    for s in steps:
        if s.request == "fit":
            item = await obs.req("GetSceneItemId", {"sceneName": s.data["sceneName"], "sourceName": s.data["sourceName"]})
            await obs.req("SetSceneItemTransform", {
                "sceneName": s.data["sceneName"], "sceneItemId": item["sceneItemId"],
                "sceneItemTransform": {"positionX": 0, "positionY": 0, "alignment": 5,
                                       "boundsType": "OBS_BOUNDS_SCALE_INNER", "boundsAlignment": 0,
                                       "boundsWidth": s.data["w"], "boundsHeight": s.data["h"]}})
        elif s.request == "enable":
            item = await obs.req("GetSceneItemId", {"sceneName": s.data["sceneName"], "sourceName": s.data["sourceName"]})
            await obs.req("SetSceneItemEnabled", {"sceneName": s.data["sceneName"], "sceneItemId": item["sceneItemId"],
                                                  "sceneItemEnabled": True})
        else:
            await obs.req(s.request, s.data)
        done.append(s.text)
    return done
