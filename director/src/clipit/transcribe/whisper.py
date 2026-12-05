"""Whisper-Backends mit Wortzeitstempeln.

- mlx:    mlx-whisper auf Apple Silicon (Mac Mini M6) – Standard
- faster: faster-whisper (CPU/CUDA) – für andere Rechner
- none:   liefert nichts; für Tests und Trockenläufe
"""
from __future__ import annotations

import logging
import math
import re
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

# Whisper erfindet bei Stille oder reinem Rauschen Text („Das ist ein sehr guter Film.“, „Untertitel im Auftrag
# des ZDF …“) und wiederholt ihn Segment für Segment. Darum: stille Abschnitte gar nicht erst transkribieren und
# typische Halluzinationen aus dem Ergebnis entfernen.
SILENCE_DBFS = -50.0   # Spitzenpegel darunter = keine Sprache (stummes Mikrofon liefert -91 dB)
HALLUCINATIONS = re.compile(
    r"untertitel (im auftrag|der amara|von stephanie)|amara\.org|vielen dank f(ü|ue)r(s| das) zus(ch)?auen|"
    r"copyright .*wdr|swr \d{4}|zdf \d{4}", re.I)


@dataclass
class RawWord:
    t0: float   # Sekunden relativ zum Audioanfang
    t1: float
    text: str
    prob: float = 1.0


class Transcriber:
    def __init__(self, backend: str, model: str, language: str = "de"):
        self.backend = backend
        self.model = model
        self.language = language

    def transcribe(self, wav: Path) -> list[RawWord]:
        if self.backend in ("mlx", "faster") and peak_dbfs(wav) < SILENCE_DBFS:
            return []
        if self.backend == "mlx":
            return _mlx(str(wav), self.model, self.language)
        if self.backend == "faster":
            return _faster(str(wav), self.model, self.language)
        return []


def _mlx(wav: str, model: str, language: str) -> list[RawWord]:
    import mlx_whisper  # type: ignore

    res = mlx_whisper.transcribe(wav, path_or_hf_repo=model, language=language, word_timestamps=True,
                                 condition_on_previous_text=False, verbose=None,
                                 hallucination_silence_threshold=2.0)
    out: list[RawWord] = []
    for seg in clean_segments(res.get("segments", [])):
        for w in seg.get("words", []) or []:
            text = w.get("word", "").strip()
            if text:
                out.append(RawWord(float(w["start"]), float(w["end"]), text, float(w.get("probability", 1.0))))
    return out


def peak_dbfs(wav: str | Path) -> float:
    """Spitzenpegel einer 16-Bit-WAV in dBFS (-inf bei völliger Stille oder unlesbarer Datei)."""
    try:
        with wave.open(str(wav), "rb") as w:
            if w.getsampwidth() != 2:
                return 0.0  # unbekanntes Format: lieber transkribieren
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    except (OSError, EOFError, wave.Error):
        return 0.0
    peak = int(np.abs(a.astype(np.int32)).max()) if a.size else 0
    return 20 * math.log10(peak / 32768) if peak else -math.inf


def _norm(text: str) -> str:
    return re.sub(r"[^\wäöüß ]+", "", text.lower()).strip()


def clean_segments(segments: list[dict]) -> list[dict]:
    """Entfernt Whisper-Halluzinationen: bekannte Abspann-Floskeln, Segmente ohne Sprache
    (hohe no_speech_prob bei schwacher Sicherheit), Wiederholschleifen (hohe Kompression oder derselbe Satz
    mehrfach hintereinander)."""
    out, seen = [], []
    for seg in segments:
        text = _norm(seg.get("text", ""))
        if not text or HALLUCINATIONS.search(text):
            continue
        if seg.get("no_speech_prob", 0) > 0.6 and seg.get("avg_logprob", 0) < -0.8:
            continue
        if seg.get("compression_ratio", 0) > 2.4:
            continue
        if len(text.split()) >= 3 and text in seen[-3:]:
            continue  # derselbe Satz kurz hintereinander: Wiederholschleife
        seen.append(text)
        out.append(seg)
    return out


@lru_cache(maxsize=2)
def _faster_model(model: str):
    from faster_whisper import WhisperModel  # type: ignore

    return WhisperModel(model, device="auto", compute_type="auto")


def _faster(wav: str, model: str, language: str) -> list[RawWord]:
    segments, _ = _faster_model(model).transcribe(wav, language=language, word_timestamps=True, vad_filter=True)
    out: list[RawWord] = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                out.append(RawWord(float(w.start), float(w.end), text, float(w.probability)))
    return out
