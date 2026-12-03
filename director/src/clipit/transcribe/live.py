"""Transkription Segment für Segment mit kurzer Überlappung, damit kein Wort an der Grenze zerschnitten wird."""
from __future__ import annotations

from pathlib import Path

from .. import media
from ..models import Word
from .whisper import Transcriber

OVERLAP_S = 2.0


def transcribe_range(transcriber: Transcriber, segments: list, t0: float, t1: float, workdir: Path,
                     track: str, speaker: str, keep_from: float | None = None, sync_offset: float = 0.0) -> list[Word]:
    """Transkribiert [t0, t1] aus den gegebenen Segmenten und gibt Wörter in Unix-Zeit zurück.

    keep_from: Wörter, die vor diesem Zeitpunkt beginnen, werden verworfen (gehören zum vorigen Block).
    """
    if not segments:
        return []
    workdir.mkdir(parents=True, exist_ok=True)
    base = segments[0]["t0"] + sync_offset
    concat = media.write_concat_list([s["path"] for s in segments], workdir / f"tx_{track}.txt")
    start = max(0.0, t0 - base)
    wav = media.write_wav(workdir / f"tx_{track}.wav", concat, start=start, dur=t1 - (base + start))
    words = []
    origin = base + start
    for w in transcriber.transcribe(wav):
        a, b = origin + w.t0, origin + w.t1
        if keep_from is not None and a < keep_from:
            continue
        words.append(Word(t0=a, t1=b, text=w.text, speaker=speaker, track=track, prob=w.prob))
    return words


def transcribe_segment(transcriber: Transcriber, db, sid: str, seg, track: str, speaker: str, workdir: Path,
                       sync_offset: float = 0.0) -> list[Word]:
    """Live-Fall: ein frisch abgeschlossenes Segment plus 2 s vom Vorgänger."""
    t0, t1 = seg["t0"] + sync_offset, seg["t1"] + sync_offset
    segs = db.segments(seg["track"], seg["t0"] - OVERLAP_S, seg["t1"])
    return transcribe_range(transcriber, segs, t0 - OVERLAP_S, t1, workdir, track, speaker,
                            keep_from=t0 - 0.05, sync_offset=sync_offset)
