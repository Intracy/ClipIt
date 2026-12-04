"""Segment-Index: findet die 10-Sekunden-Segmente, die MediaMTX aufzeichnet.

MediaMTX schreibt pro Pfad (= Spur) Dateien nach dem Muster
  <recordings>/<pfad>/<YYYY-MM-DD_HH-MM-SS-ffffff+HHMM>.mp4
Der Dateiname ist die Startzeit (lokale Zeit des Mac Mini mit Zeitzonen-Versatz, damit die
Sommer-/Winterzeit-Umstellung keine Segmente verschiebt; ältere Dateien ohne Versatz gelten als lokale Zeit). Ein Segment gilt als
abgeschlossen, sobald ein jüngeres Segment derselben Spur existiert oder die Datei
länger nicht mehr gewachsen ist.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .. import media

NAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})-(\d{1,6})([+-]\d{4}|Z)?")
EXTS = {".mp4", ".ts", ".m4s"}


@dataclass
class SegmentFile:
    path: Path
    track: str
    t0: float
    t1: float | None  # None = noch offen


def parse_start(name: str) -> float | None:
    m = NAME_RE.search(name)
    if not m:
        return None
    day, hh, mm, ss, frac, tz = m.groups()
    frac = frac.ljust(6, "0")
    stamp = dt.datetime.strptime(f"{day} {hh}:{mm}:{ss}.{frac}", "%Y-%m-%d %H:%M:%S.%f")
    if tz:
        off = 0 if tz == "Z" else (1 if tz[0] == "+" else -1) * (int(tz[1:3]) * 60 + int(tz[3:5]))
        stamp = stamp.replace(tzinfo=dt.timezone(dt.timedelta(minutes=off)))
    return stamp.timestamp()  # ohne Versatz: lokale Zeit -> Unix


def scan_track(root: Path, track: str, stale_s: float, now: float | None = None) -> list[SegmentFile]:
    folder = root / track
    if not folder.is_dir():
        return []
    now = now or time.time()
    files = []
    for p in folder.iterdir():
        if p.suffix.lower() not in EXTS:
            continue
        t0 = parse_start(p.name)
        if t0 is not None:
            files.append((t0, p))
    files.sort()
    out: list[SegmentFile] = []
    for i, (t0, p) in enumerate(files):
        if i + 1 < len(files):
            t1 = files[i + 1][0]
            # Lücke zwischen zwei Streams: echtes Ende per ffprobe
            dur = None
            if t1 - t0 > 120:
                dur = media.duration(p) or None
                t1 = t0 + dur if dur else t1
        else:
            try:
                age = now - p.stat().st_mtime
            except FileNotFoundError:
                continue
            t1 = t0 + (media.duration(p) or 0) if age > stale_s else None
        out.append(SegmentFile(p, track, t0, t1))
    return out


@dataclass
class Cut:
    """Zusammengesetzte Quelle für einen Zeitraum: Concat-Liste plus Versatz ins erste Segment."""
    concat: Path
    offset: float      # Sekunden ab Anfang der Concat-Quelle bis zum gewünschten Start
    t0: float          # Startzeit der Concat-Quelle (Unix)
    files: list[Path]


def cut_for(segments: list, t0: float, t1: float, workdir: Path, name: str, sync_offset: float = 0.0) -> Cut | None:
    """Baut eine Concat-Liste aus Segment-Zeilen (db.segments) für [t0, t1].

    sync_offset: Korrektur in Sekunden, die auf die Segmentzeiten der Spur addiert wird, damit sie
    auf der Zeitachse der Facecam liegen. Kommt das Sync-Signal in der Spur 0,2 s später an, ist sie −0,2.
    """
    if not segments:
        return None
    files = [Path(s["path"]) for s in segments]
    first_t0 = segments[0]["t0"] + sync_offset
    workdir.mkdir(parents=True, exist_ok=True)
    concat = media.write_concat_list(files, workdir / f"{name}.txt")
    return Cut(concat=concat, offset=max(0.0, t0 - first_t0), t0=first_t0, files=files)
