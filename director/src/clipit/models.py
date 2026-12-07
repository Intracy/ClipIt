"""Datenmodelle: Wörter, Signale, Kandidaten und das Clip-Rezept.

Alle Zeitpunkte sind Unix-Zeit in Sekunden (float, Wanduhr des Mac Mini). Das hält
Segmente, Transkript, Stream-Deck-Drücke, Twitch-Clips und OBS-Ereignisse auf einer Achse.
"""
from __future__ import annotations

import time
import uuid
from enum import Enum

from pydantic import BaseModel, Field


class Source(str, Enum):
    auto = "auto"          # automatische Auswahl während des Streams
    final = "final"        # Endabgleich nach Streamende
    deck = "deck"          # Stream-Deck-Knopf
    voice = "voice"        # Sprachbefehl „Clip das“
    viewer = "viewer"      # Zuschauer-Clip auf Twitch
    chat = "chat"          # Chat-Ausbruch (Emote-Welle, plötzlich viel los)
    manual = "manual"      # Dashboard


class Status(str, Enum):
    pending = "pending"        # Kandidat, noch nicht gerendert
    rendering = "rendering"
    ready = "ready"            # gerendert und geprüft, wartet auf Review
    failed = "failed"          # Render oder Prüfung fehlgeschlagen
    approved = "approved"      # freigegeben, liegt in „Bereit zum Posten“
    rejected = "rejected"
    published = "published"    # spätere Stufe: auf Plattformen veröffentlicht


class Layout(str, Enum):
    split = "split"        # Facecam oben, Game unten
    facecam = "facecam"    # nur Facecam, 9:16
    game = "game"          # nur Game, 9:16


class Word(BaseModel):
    t0: float
    t1: float
    text: str
    speaker: str = "Tobias"
    track: str = "facecam"
    prob: float = 1.0


class Signal(BaseModel):
    t: float
    kind: str              # loud_mic, loud_game, chat_rate, chat_laugh/hype/tension/fail, chat_spike, event, scene, deck, voice, viewer_clip
    value: float = 0.0
    note: str = ""


class Range(BaseModel):
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


class Candidate(BaseModel):
    """Vorschlag von Claude, bevor daraus ein Rezept wird."""
    start: float
    end: float
    hook_start: float | None = None
    hook_end: float | None = None
    cold_open: bool = False
    title: str = ""
    hook_text: str = ""
    score: int = 0
    reason: str = ""
    layout: Layout = Layout.split
    source: Source = Source.auto

    def overlap(self, other: "Candidate") -> float:
        inter = max(0.0, min(self.end, other.end) - max(self.start, other.start))
        union = max(self.end, other.end) - min(self.start, other.start)
        return inter / union if union > 0 else 0.0


class CaptionWord(BaseModel):
    t0: float                 # Zeit in der Quelle (Unix)
    t1: float
    text: str
    speaker: str = "Tobias"


class Recipe(BaseModel):
    """Ein Clip, vollständig beschrieben. FFmpeg und Resolve bauen beide daraus."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    stream_id: str
    version: int = 1
    source: Source = Source.auto
    status: Status = Status.pending
    created_at: float = Field(default_factory=time.time)
    main: Range
    cold_open: Range | None = None
    layout: Layout = Layout.split
    preset: str = "default"
    facecam_crop: list[float] | None = None
    game_crop: list[float] | None = None
    # Welche Aufnahme in welchem Bildbereich: {"facecam": <Spur oben/Nur Facecam>, "game": <Spur unten/Nur Game>}.
    # Leer = Facecam und Game. Erlaubt zusätzliche Video-ISOs (z. B. Kamera 2) statt der festen Spuren.
    panel_tracks: dict[str, str] = Field(default_factory=dict)
    title: str = ""
    hook_text: str = ""
    score: int = 0
    reason: str = ""
    captions: list[CaptionWord] = Field(default_factory=list)
    captions_enabled: bool = True
    speaker_colors: bool = True
    # Leer = Vorgabe aus den Einstellungen (render.font / render.caption_max_chars)
    caption_font: str | None = None
    caption_max_chars: int | None = Field(None, ge=6, le=40)
    output: str | None = None
    thumbnail: str | None = None
    qa: dict = Field(default_factory=dict)
    reject_reason: str | None = None
    edited_in_resolve: bool = False

    def ranges(self) -> list[Range]:
        """Reihenfolge im fertigen Clip: optional Cold Open, dann Hauptteil."""
        return ([self.cold_open] if self.cold_open else []) + [self.main]

    def output_duration(self) -> float:
        return sum(r.duration for r in self.ranges())

    def span(self) -> Range:
        rs = self.ranges()
        return Range(start=min(r.start for r in rs), end=max(r.end for r in rs))
