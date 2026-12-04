"""Erzeugt eine importierbare OBS-Szenensammlung und ein OBS-Profil für ClipIt.

Szenensammlung (Szenensammlung → Importieren):
  Live – Gameplay, Live – Just Chatting, Live – Pause   Programm für Twitch (Beispiele, frei anpassbar)
  ISO Facecam, ISO Game, ISO Gäste                      saubere Einzelspuren mit Source-Record-Filter → Mac Mini
Quellen: Kamera, Spiel (Game Capture mit Ton), Mikrofon, Discord, Desktop-Audio, ClipIt Sync
Audio-Spuren: 1 = Stream-Mix, 2 = Mic, 3 = Game, 4 = Discord.

Profil (Profil → Importieren, Ordner wählen): Video 60 fps, erweiterte Ausgabe, NVENC für Twitch,
Audiospuren 1–4 für Aufnahmen.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

# Bitmasken der Audio-Spuren in OBS (Spur 1 = 1, Spur 2 = 2, Spur 3 = 4, Spur 4 = 8)
T1, T2, T3, T4 = 1, 2, 4, 8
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
                  low_latency: bool = False) -> dict:
    """Source-Record-Filter: streamt die Szene per RTMP an MediaMTX auf dem Mac Mini.

    Die Encoder-Werte (rate_control, bitrate, keyint_sec …) liest Source Record direkt aus den Filter-Einstellungen.
    """
    settings = {
        "record_mode": 0,            # keine lokale Aufnahme
        "stream_mode": 2,            # streamen, solange OBS streamt
        "replay_buffer": False,
        "server": f"rtmp://{mac}:1935",
        "key": f"{path}?user=clipit&pass={password}",
        "encoder": "nvenc",          # Source Record wählt obs_nvenc_h264_tex (OBS ≥ 31) bzw. jim_nvenc
        "rate_control": "CBR",
        "bitrate": bitrate,
        "keyint_sec": 1,
        "preset2": preset,
        "tune": "ll" if low_latency else "hq",
        "multipass": "disabled" if low_latency else "qres",
        "profile": "high",
        "bf": 0 if low_latency else 2,
        "different_audio": True,
        "audio_track": track,
        "audio_bitrate": audio_kbps,
        "frame_rate_divisor": divisor,
        "scale": bool(resolution),
        "resolution": resolution or "",
        "scale_type": 4,             # Lanczos
    }
    return _filter(name, "source_record_filter", settings)


def scene_collection(mac: str = "192.168.1.50", password: str = "BITTE-AENDERN", canvas: tuple[int, int] = (1920, 1080),
                     sync_file: str = "C:/ClipIt/clipit-sync.mp4", name: str = "ClipIt") -> dict:
    W, H = canvas
    sources = [
        _source("Kamera", "dshow_input", {"video_device_id": "", "res_type": 1, "resolution": "1920x1080",
                                          "frame_interval": 166666, "audio_output_mode": 0,
                                          "active": True, "deactivate_when_not_showing": False}),
        _source("Spiel", "game_capture", {"capture_mode": "any_fullscreen", "capture_audio": True,
                                          "capture_cursor": False, "allow_transparency": False},
                mixers=T1 | T3),
        _source("Mikrofon", "wasapi_input_capture", {"device_id": "default", "use_device_timing": False},
                mixers=T1 | T2,
                filters=[_filter("Rauschunterdrückung", "noise_suppress_filter", {"method": "rnnoise"},
                                 "noise_suppress_filter_v2"),
                         _filter("Kompressor", "compressor_filter", {"ratio": 4.0, "threshold": -18.0,
                                                                      "attack_time": 6, "release_time": 60,
                                                                      "output_gain": 0.0}),
                         _filter("Limiter", "limiter_filter", {"threshold": -3.0, "release_time": 60})]),
        _source("Discord", "wasapi_process_output_capture",
                {"window": "Discord:Chrome_WidgetWin_1:Discord.exe", "priority": 2}, mixers=T1 | T4),
        _source("Desktop-Audio (Musik, Alerts)", "wasapi_output_capture", {"device_id": "default"}, mixers=T1),
        _source("ClipIt Sync", "ffmpeg_source", {"is_local_file": True, "local_file": sync_file, "looping": False,
                                                 "restart_on_activate": False, "clear_on_media_end": True,
                                                 "close_when_inactive": False, "hw_decode": False},
                mixers=T2 | T3 | T4),
        _source("Pause-Text", "text_gdiplus", {"text": "Gleich geht's weiter", "font": {"face": "Space Grotesk",
                "size": 96, "style": "Bold", "flags": 1}, "color": 0xFFFF94B7, "align": "center",
                "valign": "center"}, versioned="text_gdiplus_v3"),
        _source("Gäste-Bild", "text_gdiplus", {"text": "Gäste (Discord)", "font": {"face": "Space Grotesk",
                "size": 64, "style": "Bold", "flags": 1}, "color": 0xFFE8E03D}, versioned="text_gdiplus_v3"),
        _source("Hintergrund", "color_source", {"color": 0xFF0B0607, "width": W, "height": H},
                versioned="color_source_v3"),
    ]
    audio = ["Mikrofon", "Discord", "Desktop-Audio (Musik, Alerts)"]
    cam_w, cam_h = W * 0.28, H * 0.28
    scenes = [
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
        # ISO-Szenen: werden nie live geschaltet, Source Record rendert sie im Hintergrund
        _scene("ISO Facecam", [
            _item(1, "Kamera", 0, 0, W, H),
            _item(2, "ClipIt Sync", 0, 0, W, H),
        ], filters=[source_record("ClipIt → facecam", mac, "facecam", password, 2, 20000, "1920x1080")]),
        _scene("ISO Game", [
            _item(1, "Spiel", 0, 0, W, H),
            _item(2, "ClipIt Sync", 0, 0, W, H),
        ], filters=[source_record("ClipIt → game", mac, "game", password, 3, 40000, None)]),  # Game in voller Canvas-Auflösung
        _scene("ISO Gäste", [
            _item(1, "Hintergrund", 0, 0, W, H),
            _item(2, "Gäste-Bild", W * 0.25, H * 0.42, W * 0.5, H * 0.16),
            _item(3, "ClipIt Sync", 0, 0, W, H),
        ], filters=[source_record("ClipIt → guests", mac, "guests", password, 4, 500, "640x360", divisor=6,
                                  audio_kbps=128, preset="p1", low_latency=True)]),
    ]
    order = [s["name"] for s in scenes]
    return {
        "name": name,
        "current_scene": "Live – Gameplay", "current_program_scene": "Live – Gameplay",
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


def write(out: Path, mac: str, password: str, canvas: tuple[int, int], sync_file: str) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{canvas[1]}p"
    written = []
    coll = out / f"ClipIt-Szenen-{tag}.json"
    coll.write_text(json.dumps(scene_collection(mac, password, canvas, sync_file, f"ClipIt {tag}"),
                               indent=4, ensure_ascii=False), encoding="utf-8")
    written.append(coll)
    prof = out / f"ClipIt-Profil-{tag}"
    prof.mkdir(exist_ok=True)
    for fname, content in profile(canvas, name=f"ClipIt {tag}").items():
        (prof / fname).write_text(content, encoding="utf-8")
        written.append(prof / fname)
    return written
