"""Tagesarchiv auf die Synology: Rohsegmente, Clips, Transkript und Rezepte, mit Prüfsumme.

Ablage: <archiv>/<YYYY>/<YYYY-MM-DD_HHMM>/
  segments/<spur>/…mp4     Rohmaterial aus MediaMTX
  clips/<id>.mp4           alle gerenderten Clips (freigegeben und abgelehnt)
  stream.json              Transkript, Signale, Rezepte
  SHA256SUMS               Prüfsummen, nach dem Kopieren gegengeprüft
Erst wenn alles geprüft ist, löscht ClipIt die lokalen Segmente. Freigegebene Clips bleiben
zusätzlich im Ordner „Bereit zum Posten“.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path

from .config import Settings
from .db import DB
from .models import Status

log = logging.getLogger(__name__)
OPEN = [Status.pending, Status.rendering, Status.ready]


class ArchiveError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(4 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ready_to_archive(db: DB, sid: str) -> tuple[bool, str]:
    st = db.get_stream(sid)
    if not st:
        return False, "Stream unbekannt"
    if st["archived"]:
        return False, "schon archiviert"
    if st["ended"] is None:
        return False, "Stream läuft noch"
    open_ = db.clips(stream_id=sid, status=OPEN)
    if open_:
        return False, f"{len(open_)} Clip(s) noch nicht entschieden"
    return True, ""


def archive_stream(db: DB, cfg: Settings, sid: str, force: bool = False, progress=None) -> Path:
    ok, why = ready_to_archive(db, sid)
    if not ok and not force:
        raise ArchiveError(why)
    root = cfg.paths.path("archive")
    if not root.exists():
        raise ArchiveError(f"Archiv {root} nicht eingehängt")
    dest = root / sid[:4] / sid
    files: list[tuple[Path, Path]] = []
    for seg in db.stream_segments(sid):
        src = Path(seg["path"])
        if src.exists():
            files.append((src, dest / "segments" / seg["track"] / src.name))
    for clip in db.clips(stream_id=sid):
        if clip.output and Path(clip.output).exists():
            files.append((Path(clip.output), dest / "clips" / Path(clip.output).name))

    dest.mkdir(parents=True, exist_ok=True)
    (dest / "stream.json").write_text(json.dumps(db.export_stream(sid), ensure_ascii=False), encoding="utf-8")
    sums: list[str] = []
    for i, (src, dst) in enumerate(files):
        dst.parent.mkdir(parents=True, exist_ok=True)
        digest = sha256(src)
        if not (dst.exists() and dst.stat().st_size == src.stat().st_size and sha256(dst) == digest):
            shutil.copy2(src, dst)
            if sha256(dst) != digest:
                raise ArchiveError(f"Prüfsumme stimmt nicht: {dst}")
        sums.append(f"{digest}  {dst.relative_to(dest).as_posix()}")
        if progress:
            progress((i + 1) / max(1, len(files)))
    (dest / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")

    # Erst jetzt lokal aufräumen
    for src, _ in files:
        if src.is_relative_to(cfg.paths.path("recordings")):
            src.unlink(missing_ok=True)
    work = cfg.paths.path("work") / sid
    shutil.rmtree(work, ignore_errors=True)
    for clip in db.clips(stream_id=sid, status=[Status.rejected, Status.failed]):
        if clip.output:
            Path(clip.output).unlink(missing_ok=True)
    db.delete_segments(sid)
    db.mark_archived(sid)
    db.event(f"Stream {sid} archiviert ({len(files)} Dateien)")
    return dest
