"""Erzeugt eine importierbare OBS-Szenensammlung und ein OBS-Profil für ClipIt.

Szenensammlung (Szenensammlung → Importieren):
  Live – Gameplay, Live – Just Chatting, Live – Pause   Programm für Twitch (Beispiele, frei anpassbar)
  ISO Facecam, ISO Game, ISO Gäste                      saubere Einzelspuren mit Source-Record-Filter → Mac Mini
Quellen: Kamera, Spiel (Game Capture mit Ton), Mikrofon, Discord, Desktop-Audio, ClipIt Sync
Audio-Spuren: 1 = Stream-Mix, 2 = Mic, 3 = Game, 4 = Discord.

Zusätzliche ISO-Spuren aus dem Setup bekommen je eine eigene Szene „ISO <Name>“ mit Source-Record-Filter
(Audiospur 5/6 oder fest zugewiesen). Audio-only-ISOs schicken ein Mini-Bild (320×180, 2 fps) mit, weil Source Record
immer ein Video braucht; ClipIt nutzt davon nur den Ton.

platform="mac" erzeugt macOS-Quellen (AVFoundation, ScreenCaptureKit, CoreAudio) und Apple-VideoToolbox-Encoder,
"windows" DirectShow/WASAPI und NVENC. iso_only=True liefert nur die ISO-Szenen und ihre Quellen.

Profil (Profil → Importieren, Ordner wählen): Video 60 fps, erweiterte Ausgabe, NVENC für Twitch,
Audiospuren 1–4 für Aufnahmen.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

# Bitmasken der Audio-Spuren in OBS (Spur 1 = 1, Spur 2 = 2, Spur 3 = 4, Spur 4 = 8)
T1, T2, T3, T4 = 1, 2, 4, 8


def bit(track: int) -> int:
    return 1 << (track - 1)


# Quellentypen je Plattform: (id, versioned_id)
KINDS = {
    "windows": {"camera": ("dshow_input", None), "game": ("game_capture", None), "mic": ("wasapi_input_capture", None),
                "app_audio": ("wasapi_process_output_capture", None), "desktop": ("wasapi_output_capture", None),
                "text": ("text_gdiplus", "text_gdiplus_v3")},
    "mac": {"camera": ("av_capture_input", "av_capture_input_v2"), "game": ("screen_capture", None),
            "mic": ("coreaudio_input_capture", None), "app_audio": ("sck_audio_capture", None),
            "desktop": ("coreaudio_output_capture", None), "text": ("text_ft2_source", "text_ft2_source_v2")},
}
# Source-Record-Encoder (Werte so, wie das Plugin sie speichert – auf dem Mac aus OBS ausgelesen)
ENCODERS = {("windows", "h264"): ("nvenc", None, "high"),
            ("mac", "h264"): ("apple_h264", 0x61766331, "high"),    # 'avc1'
            ("mac", "hevc"): ("apple_hevc", 0x68766331, "main")}    # 'hvc1'

ALIGN_TOP_LEFT = 5
OBS_VERSION = (31 << 24)  # „gespeichert mit OBS 31“ – ältere Versionen passen Einstellungen beim Laden an
BOUNDS_SCALE_INNER = 2


def _uid(name: str) -> str:
    # Stabile UUIDs, damit erneutes Erzeugen dieselbe Datei ergibt
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"clipit/obs/{name}"))


def _source(name: str, kind: str, settings: dict, mixers: int = 0, filters: list | None = None,
            versioned: str | None = None, monitoring: int = 0, volume: float = 1.0) -> dict:
    return {
        "name": name, "uuid": _uid(name), "id": kind, "versioned_id": versioned or kind, "settings": settings,
        "mixers": mixers, "sync": 0, "flags": 0, "volume": volume, "balance": 0.5, "enabled": True, "muted": False,
        "push-to-mute": False, "push-to-mute-delay": 0, "push-to-talk": False, "push-to-talk-delay": 0,
        "hotkeys": {}, "deinterlace_mode": 0, "deinterlace_field_order": 0, "monitoring_type": monitoring,
        "private_settings": {}, "filters": filters or [], "prev_ver": OBS_VERSION,
    }


def _filter(name: str, kind: str, settings: dict, versioned: str | None = None) -> dict:
    return {"name": name, "uuid": _uid(name), "id": kind, "versioned_id": versioned or kind, "settings": settings,
            "mixers": 0, "sync": 0, "flags": 0, "volume": 1.0, "balance": 0.5, "enabled": True, "muted": False,
            "hotkeys": {}, "deinterlace_mode": 0, "deinterlace_field_order": 0, "monitoring_type": 0,
            "private_settings": {}}


def _item(item_id: int, source: str, x: float, y: float, w: float, h: float, visible: bool = True,
          locked: bool = False) -> dict:
    return {
        "name": source, "source_uuid": _uid(source), "visible": visible, "locked": locked, "rot": 0.0,
        "pos": {"x": x, "y": y}, "scale": {"x": 1.0, "y": 1.0}, "align": ALIGN_TOP_LEFT,
        "bounds_type": BOUNDS_SCALE_INNER if w else 0, "bounds_align": 0, "bounds_crop": False,
        "bounds": {"x": w, "y": h}, "crop_left": 0, "crop_top": 0, "crop_right": 0, "crop_bottom": 0,
        "id": item_id, "group_item_backup": False, "scale_filter": "disable", "blend_method": "default",
        "blend_type": "normal", "show_transition": {"duration": 0}, "hide_transition": {"duration": 0},
        "private_settings": {},
    }


def _scene(name: str, items: list[dict], filters: list | None = None) -> dict:
    return _source(name, "scene", {"id_counter": len(items), "custom_size": False, "items": items},
                   filters=filters)


def _audio_item(item_id: int, source: str) -> dict:
    return _item(item_id, source, 0, 0, 0, 0)


def source_record(name: str, mac: str, path: str, password: str, track: int, bitrate: int,
                  resolution: str | None, divisor: int = 1, audio_kbps: int = 192, preset: str = "p5",
                  low_latency: bool = False, platform: str = "windows", codec: str = "h264") -> dict:
    """Source-Record-Filter: streamt die Szene per RTMP an MediaMTX auf dem Mac Mini.

    Die Encoder-Werte (rate_control, bitrate, keyint_sec …) liest Source Record direkt aus den Filter-Einstellungen.
    """
    settings = {
        "record_mode": 0,            # keine lokale Aufnahme
        "stream_mode": 2,            # streamen, solange OBS streamt
        "replay_buffer": False,
        "server": f"rtmp://{mac}:1935",
        "key": f"{path}?user=clipit&pass={password}",
        "encoder": "nvenc",          # Windows: Source Record wählt obs_nvenc_h264_tex (OBS ≥ 31) bzw. jim_nvenc
        "rate_control": "CBR",
        "bitrate": bitrate,
        "keyint_sec": 1,
        "preset2": preset,
        "tune": "ll" if low_latency else "hq",
        "multipass": "disabled" if low_latency else "qres",
        "profile": "high",
        "bf": 0 if low_latency else 2,
        # Ton der ISO-Szene selbst aufnehmen – eine OBS-Audiospur enthielte nur, was gerade live ist
        "different_audio": False,
        "audio_track": track,
        "audio_bitrate": audio_kbps,
        "frame_rate_divisor": divisor,
        "scale": bool(resolution),
        "resolution": resolution or "",
        "scale_type": 4,             # Lanczos
    }
    if (platform, codec) not in ENCODERS:
        raise ValueError(f"Codec {codec} für {platform} nicht unterstützt (Windows: h264, Mac: h264 oder hevc)")
    enc, fourcc, prof = ENCODERS[(platform, codec)]
    settings["encoder"], settings["profile"] = enc, prof
    if fourcc:
        settings["codec_type"] = fourcc
    return _filter(name, "source_record_filter", settings)


def scene_collection(mac: str = "192.168.1.50", password: str = "BITTE-AENDERN", canvas: tuple[int, int] = (1920, 1080),
                     sync_file: str = "C:/ClipIt/clipit-sync.mp4", name: str = "ClipIt", platform: str = "windows",
                     extra: list | None = None, iso_only: bool = False, codec: str = "h264",
                     audio_only_core: tuple[str, ...] | list[str] = ()) -> dict:
    """extra: zusätzliche ISO-Spuren (config.ExtraIso oder dicts mit denselben Feldern).
    audio_only_core: feste Spuren mit „Nur Ton“ (facecam/game) – deren Filter sendet nur ein Mini-Bild."""
    if platform not in KINDS:
        raise ValueError(f"Plattform „{platform}“ unbekannt (mac oder windows)")
    K = KINDS[platform]
    W, H = canvas
    extra = [e if isinstance(e, dict) else e.model_dump() for e in (extra or [])]
    rec = dict(mac=mac, password=password, platform=platform, codec=codec)

    def src(name_: str, kind: str, settings: dict, **kw) -> dict:
        kid, ver = K[kind]
        return _source(name_, kid, settings, versioned=ver, **kw)

    def text(name_: str, txt: str, size: int, color: int) -> dict:
        font = {"face": "Space Grotesk", "size": size, "style": "Bold", "flags": 1}
        st = {"text": txt, "font": font, "color": color} if platform == "windows" else \
            {"text": txt, "font": font, "color1": color, "color2": color}
        return src(name_, "text", st)

    cam = {"video_device_id": "", "res_type": 1, "resolution": "1920x1080", "frame_interval": 166666,
           "audio_output_mode": 0, "active": True, "deactivate_when_not_showing": False} if platform == "windows" else {}
    game = {"capture_mode": "any_fullscreen", "capture_audio": True, "capture_cursor": False,
            "allow_transparency": False} if platform == "windows" else {"type": 0, "show_cursor": False}
    mic = {"device_id": "default", "use_device_timing": False} if platform == "windows" else {"device_id": "default"}
    discord = {"window": "Discord:Chrome_WidgetWin_1:Discord.exe", "priority": 2} if platform == "windows" else \
        {"type": 1, "application": "com.hnc.Discord"}
    sync_mix = T2 | T3 | T4
    for e in extra:
        if e["audio_track"] > 1:
            sync_mix |= bit(e["audio_track"])

    sources = [
        src("Kamera", "camera", cam),
        src("Spiel", "game", game, mixers=T1 | T3),
        src("Mikrofon", "mic", mic, mixers=T1 | T2,
            filters=[_filter("Rauschunterdrückung", "noise_suppress_filter", {"method": "rnnoise"},
                             "noise_suppress_filter_v2"),
                     _filter("Kompressor", "compressor_filter", {"ratio": 4.0, "threshold": -18.0,
                                                                  "attack_time": 6, "release_time": 60,
                                                                  "output_gain": 0.0}),
                     _filter("Limiter", "limiter_filter", {"threshold": -3.0, "release_time": 60})]),
        src("Discord", "app_audio", discord, mixers=T1 | T4),
        src("Desktop-Audio (Musik, Alerts)", "desktop", {"device_id": "default"}, mixers=T1),
        _source("ClipIt Sync", "ffmpeg_source", {"is_local_file": True, "local_file": sync_file, "looping": False,
                                                 "restart_on_activate": False, "clear_on_media_end": True,
                                                 "close_when_inactive": False, "hw_decode": False},
                mixers=sync_mix),
        text("Pause-Text", "Gleich geht's weiter", 96, 0xFFFF94B7),
        text("Gäste-Bild", "Gäste (Discord)", 64, 0xFFE8E03D),
        _source("Hintergrund", "color_source", {"color": 0xFF0B0607, "width": W, "height": H},
                versioned="color_source_v3"),
    ]
    known = {x["name"] for x in sources}
    # Quellen für zusätzliche ISOs: vorhandene wiederverwenden, sonst Platzhalter anlegen (Gerät in OBS wählen)
    for e in extra:
        if e["obs_source"] in known:
            continue
        mix = bit(e["audio_track"]) | (T1 if e["audio_only"] else 0)
        sources.append(src(e["obs_source"], "mic", {"device_id": "default"}, mixers=mix) if e["audio_only"]
                       else src(e["obs_source"], "camera", cam, mixers=bit(e["audio_track"])))
        known.add(e["obs_source"])
        if not e["audio_only"]:
            sources.append(text(f"{e['name']} – Beschriftung", e["name"], 64, 0xFFB794FF))

    audio = ["Mikrofon", "Discord", "Desktop-Audio (Musik, Alerts)"]
    cam_w, cam_h = W * 0.28, H * 0.28
    live = [
        _scene("Live – Gameplay", [
            _item(1, "Spiel", 0, 0, W, H),
            _item(2, "Kamera", W - cam_w - W * 0.02, H - cam_h - H * 0.03, cam_w, cam_h),
            *[_audio_item(3 + i, a) for i, a in enumerate(audio)],
        ]),
        _scene("Live – Just Chatting", [
            _item(1, "Kamera", 0, 0, W, H),
            *[_audio_item(2 + i, a) for i, a in enumerate(audio)],
        ]),
        _scene("Live – Pause", [
            _item(1, "Hintergrund", 0, 0, W, H),
            _item(2, "Pause-Text", W * 0.2, H * 0.4, W * 0.6, H * 0.2),
            *[_audio_item(3 + i, a) for i, a in enumerate(audio[1:])],
        ]),
    ]
    # ISO-Szenen: werden nie live geschaltet, Source Record rendert sie im Hintergrund
    def core_rec(name_: str, path: str, track: int, bitrate: int, resolution: str | None) -> dict:
        if path in audio_only_core:
            return source_record(name_, path=path, track=track, bitrate=150, resolution="320x180", divisor=30,
                                 audio_kbps=160, preset="p1", low_latency=True, **rec)
        return source_record(name_, path=path, track=track, bitrate=bitrate, resolution=resolution, **rec)

    iso = [
        _scene("ISO Facecam", [
            _item(1, "Kamera", 0, 0, W, H),
            _item(2, "Mikrofon", 0, 0, 0, 0),
            _item(3, "ClipIt Sync", 0, 0, W, H),
        ], filters=[core_rec("ClipIt → facecam", "facecam", 2, 20000, "1920x1080")]),
        _scene("ISO Game", [
            _item(1, "Spiel", 0, 0, W, H),
            _item(2, "ClipIt Sync", 0, 0, W, H),
        ], filters=[core_rec("ClipIt → game", "game", 3, 40000, None)]),
        _scene("ISO Gäste", [
            _item(1, "Hintergrund", 0, 0, W, H),
            _item(2, "Gäste-Bild", W * 0.25, H * 0.42, W * 0.5, H * 0.16),
            _item(3, "Discord", 0, 0, 0, 0),
            _item(4, "ClipIt Sync", 0, 0, W, H),
        ], filters=[source_record("ClipIt → guests", path="guests", track=4, bitrate=500, resolution="640x360",
                                  divisor=6, audio_kbps=128, preset="p1", low_latency=True, **rec)]),
    ]
    for e in extra:
        if e["audio_only"]:
            items = [_item(1, "Hintergrund", 0, 0, W, H), _item(2, e["obs_source"], 0, 0, 0, 0),
                     _item(3, "ClipIt Sync", 0, 0, W, H)]
            f = source_record(f"ClipIt → {e['id']}", path=e["id"], track=e["audio_track"], bitrate=150,
                              resolution="320x180", divisor=30, audio_kbps=160, preset="p1", low_latency=True, **rec)
        else:
            items = [_item(1, e["obs_source"], 0, 0, W, H), _item(2, "ClipIt Sync", 0, 0, W, H)]
            f = source_record(f"ClipIt → {e['id']}", path=e["id"], track=e["audio_track"], bitrate=12000,
                              resolution="1920x1080", **rec)
        iso.append(_scene(f"ISO {e['name']}", items, filters=[f]))

    if iso_only:
        used = {it["name"] for sc in iso for it in sc["settings"]["items"]}
        sources = [x for x in sources if x["name"] in used]
        scenes = iso
    else:
        scenes = live + iso
    order = [x["name"] for x in scenes]
    current = order[0]
    return {
        "name": name,
        "current_scene": current, "current_program_scene": current,
        "scene_order": [{"name": n} for n in order],
        "sources": sources + scenes,
        "groups": [], "quick_transitions": [], "transitions": [], "saved_projectors": [],
        "current_transition": "Überblenden", "transition_duration": 300,
        "preview_locked": False, "scaling_enabled": False, "scaling_level": 0,
        "scaling_off_x": 0.0, "scaling_off_y": 0.0, "virtual-camera": {"type2": 3}, "modules": {},
        "resolution": {"x": W, "y": H},
    }


def profile(canvas: tuple[int, int] = (1920, 1080), twitch_kbps: int = 8000, name: str = "ClipIt") -> dict[str, str]:
    """Dateien eines OBS-Profilordners (basic.ini, streamEncoder.json, recordEncoder.json, service.json)."""
    W, H = canvas
    out_w, out_h = (1920, 1080)
    basic = f"""[General]
Name={name}

[Video]
BaseCX={W}
BaseCY={H}
OutputCX={out_w}
OutputCY={out_h}
FPSType=0
FPSCommon=60
ScaleType=lanczos
ColorFormat=NV12
ColorSpace=709
ColorRange=Partial
SdrWhiteLevel=300
HdrNominalPeak=1000

[Audio]
SampleRate=48000
ChannelSetup=Stereo
MeterDecayRate=23.53
PeakMeterType=0

[Output]
Mode=Advanced
DelayEnable=false
Reconnect=true
RetryDelay=2
MaxRetries=25

[AdvOut]
ApplyServiceSettings=true
UseRescale=false
TrackIndex=1
VodTrackEnabled=false
Encoder=obs_nvenc_h264_tex
AudioEncoder=ffmpeg_aac
RecType=Standard
RecFormat2=mkv
RecTracks=15
RecEncoder=obs_nvenc_h264_tex
RecAudioEncoder=ffmpeg_aac
RecRB=false
Track1Bitrate=160
Track2Bitrate=192
Track3Bitrate=192
Track4Bitrate=128
Track1Name=Stream-Mix
Track2Name=Mic
Track3Name=Game
Track4Name=Discord
"""
    stream_enc = {"rate_control": "CBR", "bitrate": twitch_kbps, "keyint_sec": 2, "preset2": "p6", "tune": "hq",
                  "multipass": "qres", "profile": "high", "bf": 2, "lookahead": False, "psycho_aq": True}
    rec_enc = {"rate_control": "CQP", "cqp": 18, "keyint_sec": 2, "preset2": "p5", "tune": "hq",
               "multipass": "qres", "profile": "high", "bf": 2}
    service = {"type": "rtmp_common", "settings": {"service": "Twitch", "server": "auto", "key": "",
                                                    "bwtest": False}}
    return {
        "basic.ini": basic,
        "streamEncoder.json": json.dumps(stream_enc, indent=4),
        "recordEncoder.json": json.dumps(rec_enc, indent=4),
        "service.json": json.dumps(service, indent=4),
    }


def write(out: Path, mac: str, password: str, canvas: tuple[int, int], sync_file: str, platform: str = "windows",
          extra: list | None = None, iso_only: bool = False, codec: str = "h264",
          audio_only_core: tuple[str, ...] | list[str] = ()) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{canvas[1]}p"
    written = []
    kind = "ISO-Szenen" if iso_only else "Szenen"
    coll = out / f"ClipIt-{kind}-{tag}.json"
    coll.write_text(json.dumps(scene_collection(mac, password, canvas, sync_file,
                                                f"ClipIt {'ISO ' if iso_only else ''}{tag}", platform, extra,
                                                iso_only, codec, audio_only_core),
                               indent=4, ensure_ascii=False), encoding="utf-8")
    written.append(coll)
    if iso_only:
        return written   # nur die Szenensammlung, Profil bleibt
    prof = out / f"ClipIt-Profil-{tag}"
    prof.mkdir(exist_ok=True)
    for fname, content in profile(canvas, name=f"ClipIt {tag}").items():
        (prof / fname).write_text(content, encoding="utf-8")
        written.append(prof / fname)
    return written
