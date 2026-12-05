"""Tagesarchiv auf die Synology: Rohsegmente, Clips, Transkript und Rezepte, mit Prüfsumme.

Ablage: <archiv>/<YYYY>/<YYYY-MM-DD_HHMM>/
  spuren/facecam.mp4       Rohmaterial je Spur als EINE Datei aus den 10-s-Segmenten. Mit [archive] compress
  spuren/game.mp4          (Standard) wird das Bild web-tauglich neu kodiert (HEVC, max. 1080p30, 5 Mbit/s),
  spuren/guests.mp4        der Ton kopiert; sonst verlustfrei per Stream-Copy. Bei einer Unterbrechung
                           oder einem Formatwechsel entsteht ab dort <spur>_teil2.mp4 usw.
  clips/<id>.mp4           alle gerenderten Clips (freigegeben und abgelehnt)
  stream.json              Transkript, Signale, Rezepte und die Startzeit jeder Spur-Datei
  SHA256SUMS               Prüfsummen
Mit [archive] combine = false werden wie früher die Einzelsegmente nach segments/<spur>/ kopiert.
Erst wenn alles geprüft ist, löscht ClipIt die lokalen Segmente. Freigegebene Clips bleiben
zusätzlich im Ordner „Bereit zum Posten“.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import time
from pathlib import Path

from . import media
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


def _probe_segment(path: Path) -> dict | None:
    """Dauer und Stream-Parameter eines Segments (für Lücken- und Formatwechsel-Erkennung)."""
    try:
        info = media.probe(path)
    except media.MediaError:
        return None
    dur = float(info.get("format", {}).get("duration") or 0)
    sig = []
    for st in info.get("streams", []):
        if st.get("codec_type") == "video":
            sig.append(("v", st.get("codec_name"), st.get("width"), st.get("height"), st.get("pix_fmt")))
        elif st.get("codec_type") == "audio":
            sig.append(("a", st.get("codec_name"), st.get("sample_rate"), st.get("channels")))
    return {"duration": dur, "sig": tuple(sig), "streams": len(sig)} if dur > 0 else None


def plan_runs(segments: list[dict], gap_s: float = 1.0) -> list[list[dict]]:
    """Teilt die Segmente einer Spur in durchgehende Abschnitte.

    Ein neuer Abschnitt beginnt bei einer Lücke (z. B. OBS hat neu verbunden) oder wenn sich Codec,
    Auflösung oder Audioformat ändern – sonst würde die Zeitachse der zusammengesetzten Datei verrutschen.
    Erwartet je Segment: path, t0, duration, sig.
    """
    runs: list[list[dict]] = []
    for seg in sorted(segments, key=lambda s: s["t0"]):
        if runs:
            last = runs[-1][-1]
            gap = seg["t0"] - (last["t0"] + last["duration"])
            if gap <= gap_s and seg["sig"] == last["sig"]:
                runs[-1].append(seg)
                continue
        runs.append([seg])
    return runs


def web_encode_args(sig: tuple, opts) -> list[str] | None:
    """FFmpeg-Videoeinstellungen für die Archivfassung – oder None, wenn sich Neukodieren nicht lohnt
    (Ton-ISO mit Mini-Bild, ohne Bild, oder schon klein)."""
    v = next((x for x in sig if x[0] == "v"), None)
    if not opts or not getattr(opts, "compress", False) or not v or not v[3] or v[3] < 480:
        return None
    vf = f"fps={opts.fps},scale=-2:'min(ih,{opts.max_height})':flags=lanczos,format=yuv420p"
    if media.has_encoder("hevc_videotoolbox"):
        enc = ["-c:v", "hevc_videotoolbox", "-b:v", opts.video_bitrate, "-tag:v", "hvc1", "-allow_sw", "1"]
    else:
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24"]
    return ["-vf", vf, *enc, "-g", str(opts.fps * 2)]


def combine_track(segments: list[dict], track: str, dest: Path, workdir: Path, compress=None) -> list[dict]:
    """Fügt die Segmente einer Spur zu einer Datei pro Abschnitt zusammen – verlustfrei oder (compress =
    ArchiveCfg mit compress=True) mit web-tauglich neu kodiertem Bild."""
    probed = []
    for seg in segments:
        src = Path(seg["path"])
        info = _probe_segment(src) if src.exists() else None
        if info:
            probed.append({"path": src, "t0": seg["t0"], **info})
    runs = plan_runs(probed)
    out = []
    for n, run in enumerate(runs, 1):
        name = f"{track}.mp4" if len(runs) == 1 else f"{track}_teil{n}.mp4"
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / name
        part = target.with_name(target.name + ".part")
        lst = workdir / f"archive_{track}_{n}.txt"
        media.write_concat_list([s["path"] for s in run], lst)
        expected = sum(s["duration"] for s in run)
        web = web_encode_args(run[0]["sig"], compress)
        if web:
            cmd = [media.FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                   "-map", "0:v:0", "-map", "0:a?", *web, "-c:a", "copy", "-movflags", "+faststart", "-f", "mp4", str(part)]
        else:
            cmd = [media.FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                   "-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero", "-f", "mp4", str(part)]
        media.run(cmd, timeout=max(7200, int(expected * 3) + 600))
        got = media.duration(part)
        if abs(got - expected) > max(1.5, expected * 0.005):
            part.unlink(missing_ok=True)
            raise ArchiveError(f"{name}: Länge {got:.1f} s statt {expected:.1f} s – Segmente bleiben erhalten")
        check = _probe_segment(part)
        # Beim Neukodieren ändern sich Codec und Auflösung – geprüft wird, dass Bild und Ton noch da sind
        if not check or sorted(x[0] for x in check["sig"]) != sorted(x[0] for x in run[0]["sig"]):
            part.unlink(missing_ok=True)
            raise ArchiveError(f"{name}: Spuren fehlen nach dem Zusammenfügen – Segmente bleiben erhalten")
        part.replace(target)
        v = next((x for x in run[0]["sig"] if x[0] == "v"), None)
        a = next((x for x in run[0]["sig"] if x[0] == "a"), None)
        if web:
            v = next((x for x in check["sig"] if x[0] == "v"), v)
        out.append({"track": track, "file": name, "start": run[0]["t0"], "compressed": bool(web),
                    "start_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(run[0]["t0"])),
                    "duration": round(got, 3), "segments": len(run),
                    "video": f"{v[1]} {v[2]}×{v[3]}" if v else None, "audio": f"{a[1]} {a[2]} Hz {a[3]} ch" if a else None})
    return out


def archive_stream(db: DB, cfg: Settings, sid: str, force: bool = False, progress=None) -> Path:
    ok, why = ready_to_archive(db, sid)
    if not ok and not force:
        raise ArchiveError(why)
    root = cfg.paths.path("archive")
    if not root.exists():
        raise ArchiveError(f"Archiv {root} nicht eingehängt")
    dest = root / sid[:4] / sid
    dest.mkdir(parents=True, exist_ok=True)
    segments = [dict(s) for s in db.stream_segments(sid)]
    local = [Path(s["path"]) for s in segments if Path(s["path"]).exists()]
    copies: list[tuple[Path, Path]] = []
    combined: list[dict] = []
    if cfg.archive.combine:
        # Pro Spur eine zusammenhängende Datei statt vieler 10-s-Segmente
        work = cfg.paths.path("work") / sid
        work.mkdir(parents=True, exist_ok=True)
        tracks = sorted({s["track"] for s in segments})
        for i, track in enumerate(tracks):
            combined += combine_track([s for s in segments if s["track"] == track], track, dest / "spuren", work,
                                      cfg.archive)
            if progress:
                progress(0.8 * (i + 1) / max(1, len(tracks)))
    else:
        copies += [(p, dest / "segments" / s["track"] / p.name) for s, p in
                   ((s, Path(s["path"])) for s in segments) if p.exists()]
    for clip in db.clips(stream_id=sid):
        if clip.output and Path(clip.output).exists():
            copies.append((Path(clip.output), dest / "clips" / Path(clip.output).name))

    export = db.export_stream(sid)
    export["archiv_dateien"] = combined   # Startzeit je Datei: damit lässt sich später jede Stelle wiederfinden
    (dest / "stream.json").write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    sums: list[str] = []
    for i, (src, dst) in enumerate(copies):
        dst.parent.mkdir(parents=True, exist_ok=True)
        digest = sha256(src)
        if not (dst.exists() and dst.stat().st_size == src.stat().st_size and sha256(dst) == digest):
            shutil.copy2(src, dst)
            if sha256(dst) != digest:
                raise ArchiveError(f"Prüfsumme stimmt nicht: {dst}")
        sums.append(f"{digest}  {dst.relative_to(dest).as_posix()}")
        if progress:
            progress(0.8 + 0.2 * (i + 1) / max(1, len(copies)))
    for f in combined:
        p = dest / "spuren" / f["file"]
        sums.append(f"{sha256(p)}  {p.relative_to(dest).as_posix()}")
    sums.append(f"{sha256(dest / 'stream.json')}  stream.json")
    (dest / "SHA256SUMS").write_text("\n".join(sorted(sums, key=lambda x: x.split("  ", 1)[1])) + "\n", encoding="utf-8")

    # Erst jetzt lokal aufräumen
    for src in local:
        if src.is_relative_to(cfg.paths.path("recordings")):
            src.unlink(missing_ok=True)
    work = cfg.paths.path("work") / sid
    shutil.rmtree(work, ignore_errors=True)
    for clip in db.clips(stream_id=sid, status=[Status.rejected, Status.failed]):
        if clip.output:
            Path(clip.output).unlink(missing_ok=True)
    db.delete_segments(sid)
    db.mark_archived(sid)
    what = (f"{len(combined)} Spur-Datei(en) aus {len(local)} Segmenten" if combined else f"{len(copies)} Dateien")
    db.event(f"Stream {sid} archiviert: {what}")
    return dest


# ---------------------------------------------------------------- Aufnahmen löschen
RAW_DIRS = ("spuren", "segments")    # Rohmaterial im Archivordner; clips/, stream.json usw. bleiben


def _archive_dir(cfg: Settings, sid: str) -> Path:
    return cfg.paths.path("archive") / sid[:4] / sid


def recordings(db: DB, cfg: Settings, sid: str) -> dict:
    """Was „Aufnahmen löschen“ entfernen würde: lokale Segmente und das Rohmaterial im NAS-Archiv."""
    st = db.get_stream(sid)
    if not st:
        raise ArchiveError("Stream unbekannt")
    rec_root = cfg.paths.path("recordings")
    local = [p for p in (Path(s["path"]) for s in db.stream_segments(sid)) if p.exists() and p.is_relative_to(rec_root)]
    root = cfg.paths.path("archive")
    mounted = root.exists()
    nas = []
    if mounted:
        for d in RAW_DIRS:
            base = _archive_dir(cfg, sid) / d
            if base.exists():
                nas += [p for p in base.rglob("*") if p.is_file()]
    size = lambda ps: sum(p.stat().st_size for p in ps)  # noqa: E731
    return {"local": local, "nas": nas, "local_bytes": size(local), "nas_bytes": size(nas),
            "nas_mounted": mounted, "archived": bool(st["archived"]), "live": st["ended"] is None}


def delete_recordings(db: DB, cfg: Settings, sid: str) -> dict:
    """Löscht das Rohmaterial (ISO-Aufnahmen) eines beendeten Streams – lokal und im NAS-Archiv.
    Clips, Transkript, Rezepte und „Bereit zum Posten“ bleiben."""
    info = recordings(db, cfg, sid)
    if info["live"]:
        raise ArchiveError("Stream läuft noch – Aufnahmen erst nach dem Ende löschen")
    if info["archived"] and not info["nas_mounted"]:
        raise ArchiveError(f"Archiv {cfg.paths.path('archive')} nicht eingehängt – Aufnahmen dort nicht erreichbar")
    for p in info["local"]:
        p.unlink(missing_ok=True)
    dest = _archive_dir(cfg, sid)
    for d in RAW_DIRS:
        shutil.rmtree(dest / d, ignore_errors=True)
    sums = dest / "SHA256SUMS"
    if sums.exists():   # Prüfsummenliste ohne die gelöschten Dateien
        keep = [ln for ln in sums.read_text(encoding="utf-8").splitlines()
                if ln.strip() and ln.split("  ", 1)[-1].split("/", 1)[0] not in RAW_DIRS]
        sums.write_text("\n".join(keep) + "\n", encoding="utf-8")
    shutil.rmtree(cfg.paths.path("work") / sid, ignore_errors=True)   # Schnittdateien und Quellvorschauen
    db.delete_segments(sid)
    db.mark_recordings_deleted(sid)
    freed = info["local_bytes"] + info["nas_bytes"]
    log.info("Aufnahmen von %s gelöscht: %d Dateien, %.1f GB", sid, len(info["local"]) + len(info["nas"]), freed / 1e9)
    return {"files": len(info["local"]) + len(info["nas"]), "bytes": freed}
