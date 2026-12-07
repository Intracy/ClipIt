"""Konfiguration: TOML-Datei plus Geheimnisse aus .env / Umgebungsvariablen."""
from __future__ import annotations

import os
import re
import tomllib
from typing import Literal
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_CONFIG = Path("~/ClipIt/clipit.toml").expanduser()


def _expand(p: str) -> Path:
    return Path(os.path.expandvars(p)).expanduser()


class Paths(BaseModel):
    recordings: str = "~/ClipIt/recordings"
    work: str = "~/ClipIt/work"
    clips: str = "~/ClipIt/clips"
    ready: str = "~/ClipIt/bereit-zum-posten"
    archive: str = "/Volumes/ClipIt-Archiv"
    db: str = "~/ClipIt/clipit.db"

    def path(self, name: str) -> Path:
        return _expand(getattr(self, name))


CORE_TRACKS = {"facecam": "Facecam", "game": "Game", "guests": "Gäste (Discord)"}
CORE_AUDIO_TRACK = {"facecam": 2, "game": 3, "guests": 4}
ISO_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")


class CoreIso(BaseModel):
    """Einstellbares an den festen ISO-Spuren. Pfad und Audiospur (2/3/4) bleiben fest, weil Layout,
    Sync und die OBS-Vorlagen darauf aufbauen. Die Spiel-Lautstärke im Clip steht in render.game_volume."""
    name: str = ""
    obs_source: str = ""          # Quelle in OBS für die ISO-Szene (Einrichtung per Knopf)
    transcribe: bool = False
    speaker: str = ""             # Sprechername im Transkript (Facecam = Hauptsprecher, eigene Untertitelfarbe)
    mix: bool = True              # Ton in die Clips mischen
    volume: float = Field(1.0, ge=0, le=2)
    # Nur den Ton nutzen (z. B. Facecam ohne Kamera): Bild wird nicht gerendert, Source Record sendet ein Mini-Bild
    audio_only: bool = False


CORE_DEFAULTS = {
    "facecam": {"name": "Facecam", "obs_source": "Kamera", "transcribe": True, "speaker": "Tobias"},
    "game": {"name": "Game", "obs_source": "Spiel", "transcribe": False, "speaker": "Game"},
    "guests": {"name": "Gäste (Discord)", "obs_source": "Discord", "transcribe": True, "speaker": "Gäste", "audio_only": True},
}


class ExtraIso(BaseModel):
    """Zusätzliche ISO-Spur: OBS schickt sie per Source Record an MediaMTX, ClipIt nimmt sie auf.

    id ist zugleich der MediaMTX-Pfad und der Ordnername unter recordings/.
    """
    id: str
    name: str = ""
    audio_only: bool = False      # nur Ton (z. B. zweites Mikrofon); OBS schickt ein Mini-Bild mit
    obs_source: str = ""          # Quelle in OBS, die in die ISO-Szene kommt (leer = Name)
    audio_track: int = Field(0, ge=0, le=6)  # OBS-Audiospur für Source Record (0 = automatisch 5/6)
    transcribe: bool = False      # ins Live-Transkript (Sprecher = speaker)
    speaker: str = ""
    mix: bool = True              # Ton in die Clips mischen
    volume: float = Field(1.0, ge=0, le=2)

    @model_validator(mode="after")
    def _check(self) -> "ExtraIso":
        self.id = self.id.strip().lower()
        if not ISO_ID_RE.match(self.id):
            raise ValueError(f"ISO-Kennung „{self.id}“: 2–32 Zeichen, nur a–z, 0–9, _ und -, Anfang Buchstabe/Ziffer")
        if self.id in CORE_TRACKS or self.id in ("all", "all_others"):
            raise ValueError(f"ISO-Kennung „{self.id}“ ist reserviert")
        self.name = self.name.strip() or self.id
        self.obs_source = self.obs_source.strip() or self.name
        self.speaker = self.speaker.strip() or self.name
        return self


class Tracks(BaseModel):
    facecam: str = "facecam"
    game: str = "game"
    guests: str = "guests"
    extra: list[ExtraIso] = Field(default_factory=list)
    core: dict[str, CoreIso] = Field(default_factory=dict, validate_default=True)

    @field_validator("core", mode="before")
    @classmethod
    def _core_defaults(cls, v):
        """Teilangaben (z. B. nur speaker in clipit.toml) mit den Standardwerten der Spur ergänzen."""
        v = v or {}
        out = {}
        for role, dflt in CORE_DEFAULTS.items():
            given = v.get(role) or {}
            if isinstance(given, BaseModel):
                given = given.model_dump()
            out[role] = {**dflt, **given}
        return out

    @model_validator(mode="after")
    def _unique(self) -> "Tracks":
        core = {}
        for role, dflt in CORE_DEFAULTS.items():   # fehlende Felder/Spuren mit Standardwerten füllen
            c = self.core[role]
            for k in ("name", "obs_source", "speaker"):
                if not getattr(c, k).strip():
                    setattr(c, k, dflt[k])
                setattr(c, k, getattr(c, k).strip())
            core[role] = c
        self.core = core
        seen = set(self.all_core().values())
        used = set(CORE_AUDIO_TRACK.values())
        free = [5, 6]
        for e in self.extra:
            if e.id in seen:
                raise ValueError(f"ISO-Kennung „{e.id}“ doppelt")
            seen.add(e.id)
        for e in self.extra:          # feste Spuren zuerst belegen, dann „automatisch“ verteilen
            if e.audio_track:
                if e.audio_track in used and e.audio_track != 1:
                    raise ValueError(f"OBS-Audiospur {e.audio_track} ist schon vergeben ({e.name})")
                used.add(e.audio_track)
        for e in self.extra:
            if not e.audio_track:
                nxt = next((t for t in free if t not in used), None)
                if nxt is None:
                    raise ValueError("OBS hat nur 6 Audiospuren (2–4 belegt ClipIt) – für mehr ISOs Spur 1 "
                                     "(Stream-Mix) oder eine vorhandene Spur fest zuweisen")
                e.audio_track = nxt
                used.add(nxt)
        speakers = [c.speaker for c in core.values() if c.transcribe] + [e.speaker for e in self.extra if e.transcribe]
        dup = {x for x in speakers if speakers.count(x) > 1}
        if dup:
            raise ValueError(f"Sprechername „{dup.pop()}“ mehrfach vergeben – jede transkribierte Spur braucht einen eigenen")
        return self

    def all_core(self) -> dict[str, str]:
        return {"facecam": self.facecam, "game": self.game, "guests": self.guests}

    def all(self) -> dict[str, str]:
        """Rolle → MediaMTX-Pfad, für alle Spuren (feste und zusätzliche)."""
        return {**self.all_core(), **{e.id: e.id for e in self.extra}}

    def extra_by_id(self, role: str) -> ExtraIso | None:
        return next((e for e in self.extra if e.id == role), None)

    def info(self) -> list[dict]:
        """Alle Spuren mit Anzeigename und Eigenschaften (für Dashboard und OBS-Export)."""
        core = [{"role": r, "path": p, "audio_only": False, "core": True, "audio_track": CORE_AUDIO_TRACK[r],
                 "id": r, **self.core[r].model_dump()} for r, p in self.all_core().items()]
        return core + [{"role": e.id, "path": e.id, "core": False, **e.model_dump()} for e in self.extra]

    @property
    def main_speaker(self) -> str:
        return self.core["facecam"].speaker

    def audio_only(self, role: str) -> bool:
        if role in self.core:
            return self.core[role].audio_only
        e = self.extra_by_id(role)
        return bool(e and e.audio_only)


class ArchiveCfg(BaseModel):
    # Segmente einer Spur beim Archivieren verlustfrei zu einer Datei zusammenfügen (statt vieler 10-s-Dateien)
    combine: bool = True
    # Videospuren dabei web-tauglich neu kodieren (HEVC per VideoToolbox): ca. 4–5× kleiner als die
    # 20-Mbit/s-ISOs, für Nachbearbeitung und Social-Clips weiterhin gut. Ton wird unverändert übernommen.
    compress: bool = True
    video_bitrate: str = "5M"     # bei 1080p30 ein guter Kompromiss aus Größe und Qualität (~2,2 GB/h)
    max_height: int = Field(1080, ge=360, le=2160)
    fps: int = Field(30, ge=15, le=60)


class StreamCfg(BaseModel):
    # Ohne OBS-Signal gilt der Stream als beendet, wenn so lange keine Segmente mehr kommen
    end_after_s: int = 90
    segment_s: int = 10
    # Stoppt der Stream in OBS, beendet ClipIt sofort Aufnahme und ISO-Eingänge und startet den Endabgleich
    stop_with_obs: bool = True


class MediaMTXCfg(BaseModel):
    api: str = "http://127.0.0.1:9997"
    # RTMP-Port von MediaMTX; die Live-Vorschau liest die Eingänge darüber lokal mit
    rtmp_port: int = 1935


class TranscribeCfg(BaseModel):
    backend: str = "mlx"
    language: str = "de"
    live_model: str = "mlx-community/whisper-small-mlx"
    final_model: str = "mlx-community/whisper-large-v3-turbo"
    voice_phrases: list[str] = Field(default_factory=lambda: ["clip das", "clip that"])


# US-Dollar pro Million Tokens [Eingabe, Ausgabe], Stand Anthropic-Preisliste 11/2026.
# Gilt, wenn unter [claude.prices] für ein Modell nichts eingetragen ist.
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4-6": (3.00, 15.00),
}


class ClaudeCfg(BaseModel):
    model_live: str = "claude-haiku-5-5"
    model_final: str = "claude-sonnet-5-5"
    window_minutes: float = 8
    interval_minutes: float = 4
    budget_per_stream: int = 12
    min_score: int = 60
    daily_cost_limit_usd: float = 10.0
    vision_qa: bool = True
    # Denktiefe (low/medium/high) und Obergrenze pro Antwort; das Nachdenken zählt mit.
    effort: Literal["low", "medium", "high"] = "medium"
    max_tokens: int = Field(16000, ge=2000, le=32000)
    # Eigene Preise in US-Dollar pro Million Tokens [Eingabe, Ausgabe]; sonst gilt DEFAULT_PRICES.
    prices: dict[str, list[float]] = Field(default_factory=dict)


class MomentCfg(BaseModel):
    before_s: float = 90
    after_s: float = 30
    voice_cooldown_s: float = 20


class RenderCfg(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 60
    video_codec: str = "h264_videotoolbox"
    video_bitrate: str = "16M"
    audio_bitrate: str = "192k"
    max_seconds: float = 60
    target_min_seconds: float = 20
    target_max_seconds: float = 45
    game_volume: float = 0.6
    # Wird aus tracks.core.facecam.speaker gesetzt (nicht in clipit.toml): Untertitelfarbe des Hauptsprechers
    main_speaker: str = Field("Tobias", exclude=True)
    core_mix: dict[str, float] = Field(default_factory=dict, exclude=True)   # Lautstärke Facecam/Gäste
    core_muted: list[str] = Field(default_factory=list, exclude=True)        # feste Spuren ohne Ton im Clip
    font: str = "Space Grotesk"
    caption_size: int = 72
    # Höchstens so viele Zeichen stehen gleichzeitig als Untertitel im Bild (bei max. 3 Wörtern)
    caption_max_chars: int = Field(18, ge=6, le=40)


class ResolveCfg(BaseModel):
    mode: str = "direct"
    mcp_command: str = ""
    project_prefix: str = "ClipIt"


class TwitchCfg(BaseModel):
    broadcaster_login: str = ""
    poll_clips_s: int = 60
    # Verzögerung zwischen Mac-Aufnahme und dem, was Zuschauer sehen (für Clips ohne vod_offset)
    latency_s: float = 4.0
    # Auch nach Streamende noch nach Zuschauer-Clips (z. B. aus dem VOD) suchen, so viele Stunden
    clips_after_end_h: float = 24.0


def _default_emotes() -> dict[str, list[str]]:
    return {
        "laugh": ["LUL", "LULW", "KEKW", "OMEGALUL", "ICANT", "KEK", "LMAO", "pepeLaugh", "EleGiggle", "4Head",
                  "Kappa", "😂", "🤣", "💀"],
        "hype": ["PogChamp", "Pog", "POGGERS", "PogU", "POGGIES", "WOW", "Wow", "OMG", "EZ", "Clap", "GG", "W",
                 "HYPERS", "catJAM", "🔥", "😮", "🤯", "👏"],
        "tension": ["monkaS", "monkaW", "monkaGIGA", "Sweating", "😱", "😬", "👀"],
        "fail": ["F", "Sadge", "NotLikeThis", "BibleThump", "RIP", "L", "FailFish", "PepeHands", "😭"],
    }


class ChatCfg(BaseModel):
    """Chat-Reaktionen als Signal und Auslöser (Twitch EventSub)."""
    enabled: bool = True
    # Länge eines Messfensters
    bucket_s: float = 5.0
    # Ausbruch: so viel mehr Nachrichten als üblich …
    spike_factor: float = 3.0
    # … und mindestens so viele Nachrichten im Fenster
    min_messages: int = 8
    # Welle: mindestens so viele gewichtete Reaktionen (Lachen, Wow …) in einem Fenster
    min_reactions: float = 6.0
    # Chat reagiert verzögert (Stream-Latenz + Reaktionszeit): Anker so viele Sekunden zurück
    delay_s: float = 10.0
    # Höchstens ein Chat-Auslöser in diesem Abstand
    cooldown_s: float = 90.0
    # Chat-Ausbrüche lösen einen Clip-Vorschlag aus (sonst nur Signal für Claude)
    trigger: bool = True
    # Emotes und Wörter je Stimmung; eigene Kanal-Emotes hier ergänzen
    emotes: dict[str, list[str]] = Field(default_factory=_default_emotes)


HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


class ObsCfg(BaseModel):
    """Streaming-PC: IP/Name, obs-websocket-Port und ob nur dieser PC Spuren senden darf."""
    host: str = ""
    port: int = Field(4455, ge=1, le=65535)
    sync_media_source: str = "ClipIt Sync"
    # Nur der Streaming-PC darf Spuren an MediaMTX schicken (sonst das ganze Heimnetz)
    restrict_sender: bool = False
    # Veraltet: vollständige WebSocket-Adresse aus älteren Konfigurationen, wird in host/port übernommen
    url: str = Field("", exclude=True)

    @model_validator(mode="after")
    def _migrate_url(self) -> "ObsCfg":
        if self.url and not self.host:
            parts = urlsplit(self.url)
            if parts.hostname:
                self.host = parts.hostname
                self.port = parts.port or self.port
        self.url = ""
        self.host = self.host.strip()
        if self.host and not HOST_RE.match(self.host):
            raise ValueError(f"IP/Name des Streaming-PC ungültig: „{self.host}“")
        return self

    @property
    def ws_url(self) -> str:
        return f"ws://{self.host}:{self.port}" if self.host else ""


class NotifyCfg(BaseModel):
    ntfy_url: str = ""
    batch_minutes: int = 15


class ServerCfg(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8080
    pin: str = ""
    # Feste LAN-Adresse des Mac Mini, für Links in Push-Nachrichten
    public_host: str = "clipit.local"
    # Schlüssel für Stream-Deck- und Skript-Aufrufe ohne PIN-Sitzung (leer = nur PIN/localhost)
    trigger_key: str = ""


class LayoutPreset(BaseModel):
    # Twitch-Kategorien, bei denen dieses Preset automatisch greift (Teilstring, ohne Groß/klein)
    match: list[str] = Field(default_factory=list)
    # Interessensbereich in der Quelle als Anteil (x, y, w, h); der Render schneidet
    # daraus das passende Seitenverhältnis mittig heraus.
    facecam_crop: list[float] = Field(default_factory=lambda: [0.0, 0.0, 1.0, 1.0])
    game_crop: list[float] = Field(default_factory=lambda: [0.0, 0.0, 1.0, 1.0])


class Settings(BaseModel):
    paths: Paths = Paths()
    tracks: Tracks = Tracks()
    stream: StreamCfg = StreamCfg()
    mediamtx: MediaMTXCfg = MediaMTXCfg()
    transcribe: TranscribeCfg = TranscribeCfg()
    claude: ClaudeCfg = ClaudeCfg()
    moment: MomentCfg = MomentCfg()
    render: RenderCfg = RenderCfg()
    resolve: ResolveCfg = ResolveCfg()
    twitch: TwitchCfg = TwitchCfg()
    archive: ArchiveCfg = ArchiveCfg()
    chat: ChatCfg = ChatCfg()
    obs: ObsCfg = ObsCfg()
    notify: NotifyCfg = NotifyCfg()
    server: ServerCfg = ServerCfg()
    layouts: dict[str, LayoutPreset] = Field(default_factory=lambda: {"default": LayoutPreset()})

    @model_validator(mode="after")
    def _derive(self) -> "Settings":
        self.render.main_speaker = self.tracks.main_speaker
        self.render.core_mix = {r: c.volume for r, c in self.tracks.core.items() if r != "game"}
        self.render.core_muted = [r for r, c in self.tracks.core.items() if not c.mix]
        return self

    def layout(self, name: str | None) -> LayoutPreset:
        return self.layouts.get(name or "default") or self.layouts.get("default") or LayoutPreset()

    def ensure_dirs(self) -> None:
        for name in ("recordings", "work", "clips", "ready"):
            self.paths.path(name).mkdir(parents=True, exist_ok=True)
        self.paths.path("db").parent.mkdir(parents=True, exist_ok=True)


def load_env(path: Path) -> None:
    """Minimaler .env-Leser: KEY=VALUE pro Zeile, überschreibt keine gesetzten Variablen."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_CURRENT: Path | None = None


def current_path() -> Path:
    """Pfad der zuletzt geladenen clipit.toml (dorthin schreibt das Dashboard)."""
    return _CURRENT or Path(os.environ.get("CLIPIT_CONFIG", DEFAULT_CONFIG)).expanduser()


def load(path: str | Path | None = None) -> Settings:
    global _CURRENT
    p = Path(path).expanduser() if path else Path(os.environ.get("CLIPIT_CONFIG", DEFAULT_CONFIG)).expanduser()
    _CURRENT = p
    load_env(p.parent / ".env")
    if not p.exists():
        return Settings()
    with p.open("rb") as fh:
        data = tomllib.load(fh)
    return Settings.model_validate(data)


def secret(name: str) -> str:
    return os.environ.get(name, "")
