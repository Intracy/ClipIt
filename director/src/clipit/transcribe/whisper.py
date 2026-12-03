"""Whisper-Backends mit Wortzeitstempeln.

- mlx:    mlx-whisper auf Apple Silicon (Mac Mini M6) – Standard
- faster: faster-whisper (CPU/CUDA) – für andere Rechner
- none:   liefert nichts; für Tests und Trockenläufe
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)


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
        if self.backend == "mlx":
            return _mlx(str(wav), self.model, self.language)
        if self.backend == "faster":
            return _faster(str(wav), self.model, self.language)
        return []


def _mlx(wav: str, model: str, language: str) -> list[RawWord]:
    import mlx_whisper  # type: ignore

    res = mlx_whisper.transcribe(wav, path_or_hf_repo=model, language=language, word_timestamps=True,
                                 condition_on_previous_text=False, verbose=None)
    out: list[RawWord] = []
    for seg in res.get("segments", []):
        for w in seg.get("words", []) or []:
            text = w.get("word", "").strip()
            if text:
                out.append(RawWord(float(w["start"]), float(w["end"]), text, float(w.get("probability", 1.0))))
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
