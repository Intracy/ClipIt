"""SQLite-Speicher. Eine Datei, WAL-Modus, eine Verbindung pro Aufruf (thread-sicher genug)."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .models import Recipe, Signal, Status, Word

SCHEMA = """
CREATE TABLE IF NOT EXISTS streams (
  id TEXT PRIMARY KEY, day TEXT NOT NULL, started REAL NOT NULL, ended REAL,
  game TEXT DEFAULT '', preset TEXT DEFAULT 'default', archived INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS segments (
  path TEXT PRIMARY KEY, track TEXT NOT NULL, stream_id TEXT, t0 REAL NOT NULL, t1 REAL,
  transcribed INTEGER DEFAULT 0, analyzed INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS seg_track_t0 ON segments(track, t0);
CREATE TABLE IF NOT EXISTS words (
  stream_id TEXT, track TEXT, speaker TEXT, t0 REAL, t1 REAL, text TEXT, prob REAL, pass TEXT DEFAULT 'live'
);
CREATE INDEX IF NOT EXISTS words_t ON words(stream_id, t0);
CREATE TABLE IF NOT EXISTS signals (stream_id TEXT, t REAL, kind TEXT, value REAL, note TEXT);
CREATE INDEX IF NOT EXISTS signals_t ON signals(stream_id, t);
CREATE TABLE IF NOT EXISTS clips (
  id TEXT PRIMARY KEY, stream_id TEXT, status TEXT, created REAL, updated REAL, score INTEGER, data TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, label TEXT, status TEXT, progress REAL DEFAULT 0,
  created REAL, updated REAL, error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, level TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS costs (t REAL, model TEXT, input_tokens INTEGER, output_tokens INTEGER, usd REAL);
CREATE TABLE IF NOT EXISTS moments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, stream_id TEXT, created REAL, source TEXT, start REAL, "end" REAL,
  score INTEGER, status TEXT, clip_id TEXT, data TEXT
);
CREATE INDEX IF NOT EXISTS moments_stream ON moments(stream_id, start);
CREATE TABLE IF NOT EXISTS offsets (stream_id TEXT, track TEXT, offset_s REAL, PRIMARY KEY(stream_id, track));
"""


class DB:
    def __init__(self, path: Path | str):
        self.path = str(path)
        with self.conn() as c:
            c.executescript(SCHEMA)
            c.execute("PRAGMA journal_mode=WAL")
            cols = {r["name"] for r in c.execute("PRAGMA table_info(streams)")}
            if "recordings_deleted" not in cols:   # Zeitpunkt, an dem das Rohmaterial gelöscht wurde
                c.execute("ALTER TABLE streams ADD COLUMN recordings_deleted REAL")

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # ---------- Momente (alle Kandidaten von Claude, auch die ohne Clip) ----------
    def add_moment(self, sid: str, c, status: str, clip_id: str | None = None) -> int:
        with self.conn() as cn:
            cur = cn.execute('INSERT INTO moments(stream_id, created, source, start, "end", score, status, clip_id, data) '
                             "VALUES (?,?,?,?,?,?,?,?,?)",
                             (sid, time.time(), c.source.value, c.start, c.end, c.score, status, clip_id, c.model_dump_json()))
            return cur.lastrowid

    def moments(self, sid: str) -> list[sqlite3.Row]:
        with self.conn() as cn:
            return cn.execute("SELECT * FROM moments WHERE stream_id=? ORDER BY start", (sid,)).fetchall()

    def moment(self, mid: int) -> sqlite3.Row | None:
        with self.conn() as cn:
            return cn.execute("SELECT * FROM moments WHERE id=?", (mid,)).fetchone()

    def set_moment_clip(self, mid: int, clip_id: str) -> None:
        with self.conn() as cn:
            cn.execute("UPDATE moments SET status='clip', clip_id=? WHERE id=?", (clip_id, mid))

    def moment_counts(self) -> dict[str, int]:
        with self.conn() as cn:
            return {r[0]: r[1] for r in cn.execute("SELECT stream_id, COUNT(*) FROM moments GROUP BY stream_id")}

    # ---------- Streams ----------
    def stream_for(self, t: float, gap_s: float) -> str:
        """Gibt den laufenden Stream zurück oder legt einen neuen an, wenn die Lücke zu groß ist."""
        with self.conn() as c:
            row = c.execute("SELECT * FROM streams ORDER BY started DESC LIMIT 1").fetchone()
            if row:
                last = c.execute("SELECT MAX(COALESCE(t1, t0)) AS m FROM segments WHERE stream_id=?", (row["id"],)).fetchone()["m"]
                if last is not None and t - last <= gap_s and row["ended"] is None:
                    return row["id"]
            base = time.strftime("%Y-%m-%d_%H%M", time.localtime(t))
            day = time.strftime("%Y-%m-%d", time.localtime(t))
            sid, n = base, 1
            while c.execute("SELECT 1 FROM streams WHERE id=?", (sid,)).fetchone():
                n += 1                      # Neustart in derselben Minute nach beendetem Stream
                sid = f"{base}-{n}"
            c.execute("INSERT INTO streams(id, day, started) VALUES (?,?,?)", (sid, day, t))
            return sid

    def current_stream(self) -> sqlite3.Row | None:
        with self.conn() as c:
            return c.execute("SELECT * FROM streams WHERE ended IS NULL ORDER BY started DESC LIMIT 1").fetchone()

    def get_stream(self, sid: str) -> sqlite3.Row | None:
        with self.conn() as c:
            return c.execute("SELECT * FROM streams WHERE id=?", (sid,)).fetchone()

    def end_stream(self, sid: str, t: float) -> None:
        with self.conn() as c:
            c.execute("UPDATE streams SET ended=? WHERE id=?", (t, sid))

    def set_stream_game(self, sid: str, game: str, preset: str) -> None:
        with self.conn() as c:
            c.execute("UPDATE streams SET game=?, preset=? WHERE id=?", (game, preset, sid))

    def streams(self) -> list[sqlite3.Row]:
        with self.conn() as c:
            return c.execute("SELECT * FROM streams ORDER BY started DESC").fetchall()

    # ---------- Segmente ----------
    def add_segment(self, path: str, track: str, stream_id: str, t0: float, t1: float | None) -> bool:
        with self.conn() as c:
            cur = c.execute("INSERT INTO segments(path, track, stream_id, t0, t1) VALUES (?,?,?,?,?) "
                            "ON CONFLICT(path) DO UPDATE SET t1=excluded.t1 WHERE segments.t1 IS NULL AND excluded.t1 IS NOT NULL",
                            (path, track, stream_id, t0, t1))
            return cur.rowcount > 0  # neu angelegt oder gerade abgeschlossen

    def segments(self, track: str, t0: float, t1: float) -> list[sqlite3.Row]:
        with self.conn() as c:
            return c.execute("SELECT * FROM segments WHERE track=? AND COALESCE(t1, t0 + 3600) > ? AND t0 < ? ORDER BY t0",
                             (track, t0, t1)).fetchall()

    def untranscribed(self, track: str) -> list[sqlite3.Row]:
        with self.conn() as c:
            return c.execute("SELECT * FROM segments WHERE track=? AND transcribed=0 AND t1 IS NOT NULL ORDER BY t0", (track,)).fetchall()

    def unanalyzed(self, track: str) -> list[sqlite3.Row]:
        with self.conn() as c:
            return c.execute("SELECT * FROM segments WHERE track=? AND analyzed=0 AND t1 IS NOT NULL ORDER BY t0", (track,)).fetchall()

    def mark_segment(self, path: str, field: str) -> None:
        assert field in ("transcribed", "analyzed")
        with self.conn() as c:
            c.execute(f"UPDATE segments SET {field}=1 WHERE path=?", (path,))

    def last_segment_time(self) -> float | None:
        with self.conn() as c:
            return c.execute("SELECT MAX(COALESCE(t1, t0)) AS m FROM segments").fetchone()["m"]

    def stream_segments(self, sid: str) -> list[sqlite3.Row]:
        with self.conn() as c:
            return c.execute("SELECT * FROM segments WHERE stream_id=? ORDER BY track, t0", (sid,)).fetchall()

    def known_segments(self) -> dict[str, float | None]:
        with self.conn() as c:
            return {r["path"]: r["t1"] for r in c.execute("SELECT path, t1 FROM segments")}

    def stream_bounds(self, sid: str, track: str | None = None) -> tuple[float | None, float | None]:
        q = "SELECT MIN(t0) AS a, MAX(COALESCE(t1, t0)) AS b FROM segments WHERE stream_id=?" + (" AND track=?" if track else "")
        with self.conn() as c:
            row = c.execute(q, (sid, track) if track else (sid,)).fetchone()
        return row["a"], row["b"]

    def transcript_progress(self, sid: str, tracks: list[str]) -> dict[str, dict]:
        """Je Spur: bis wohin transkribiert ist (Ende des letzten fertigen Segments), wie viele fertig
        aufgenommene Segmente noch warten und wann das neueste Segment begann."""
        if not tracks:
            return {}
        q = ",".join("?" * len(tracks))
        with self.conn() as c:
            rows = c.execute(
                f"SELECT track, MAX(CASE WHEN transcribed=1 THEN t1 END) AS done, "
                f"SUM(CASE WHEN transcribed=0 AND t1 IS NOT NULL THEN 1 ELSE 0 END) AS waiting, MAX(t0) AS newest, MIN(t0) AS first "
                f"FROM segments WHERE stream_id=? AND track IN ({q}) GROUP BY track", (sid, *tracks)).fetchall()
        return {r["track"]: {"done": r["done"], "waiting": r["waiting"] or 0, "newest": r["newest"], "first": r["first"]} for r in rows}

    def last_word_time(self, sid: str) -> float | None:
        with self.conn() as c:
            return c.execute("SELECT MAX(t1) AS m FROM words WHERE stream_id=?", (sid,)).fetchone()["m"]

    def delete_words(self, sid: str, pass_: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM words WHERE stream_id=? AND pass=?", (sid, pass_))

    def mark_archived(self, sid: str) -> None:
        with self.conn() as c:
            c.execute("UPDATE streams SET archived=1 WHERE id=?", (sid,))

    def mark_recordings_deleted(self, sid: str) -> None:
        with self.conn() as c:
            c.execute("UPDATE streams SET recordings_deleted=? WHERE id=?", (time.time(), sid))

    def delete_segments(self, sid: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM segments WHERE stream_id=?", (sid,))

    # ---------- Offsets ----------
    def set_offset(self, sid: str, track: str, offset: float) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO offsets VALUES (?,?,?)", (sid, track, offset))

    def offsets(self, sid: str) -> dict[str, float]:
        with self.conn() as c:
            return {r["track"]: r["offset_s"] for r in c.execute("SELECT * FROM offsets WHERE stream_id=?", (sid,))}

    # ---------- Wörter ----------
    def add_words(self, sid: str, words: list[Word], pass_: str = "live") -> None:
        with self.conn() as c:
            c.executemany("INSERT INTO words VALUES (?,?,?,?,?,?,?,?)",
                          [(sid, w.track, w.speaker, w.t0, w.t1, w.text, w.prob, pass_) for w in words])

    def words(self, sid: str, t0: float, t1: float, pass_: str | None = None) -> list[Word]:
        """Wörter im Zeitraum; bevorzugt die Endfassung, wenn vorhanden."""
        with self.conn() as c:
            if pass_ is None:
                has_final = c.execute("SELECT 1 FROM words WHERE stream_id=? AND pass='final' AND t0 BETWEEN ? AND ? LIMIT 1",
                                      (sid, t0, t1)).fetchone()
                pass_ = "final" if has_final else "live"
            rows = c.execute("SELECT * FROM words WHERE stream_id=? AND pass=? AND t1>? AND t0<? ORDER BY t0",
                             (sid, pass_, t0, t1)).fetchall()
        return [Word(t0=r["t0"], t1=r["t1"], text=r["text"], speaker=r["speaker"], track=r["track"], prob=r["prob"]) for r in rows]

    # ---------- Signale ----------
    def add_signals(self, sid: str, signals: list[Signal]) -> None:
        with self.conn() as c:
            c.executemany("INSERT INTO signals VALUES (?,?,?,?,?)", [(sid, s.t, s.kind, s.value, s.note) for s in signals])

    def signals(self, sid: str, t0: float, t1: float, kinds: tuple[str, ...] | None = None) -> list[Signal]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM signals WHERE stream_id=? AND t BETWEEN ? AND ? ORDER BY t", (sid, t0, t1)).fetchall()
        out = [Signal(t=r["t"], kind=r["kind"], value=r["value"], note=r["note"]) for r in rows]
        return [s for s in out if not kinds or s.kind in kinds]

    # ---------- Clips ----------
    def save_clip(self, r: Recipe) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO clips VALUES (?,?,?,?,?,?,?)",
                      (r.id, r.stream_id, r.status.value, r.created_at, time.time(), r.score, r.model_dump_json()))

    def clip(self, cid: str) -> Recipe | None:
        with self.conn() as c:
            row = c.execute("SELECT data FROM clips WHERE id=?", (cid,)).fetchone()
        return Recipe.model_validate_json(row["data"]) if row else None

    def clips(self, stream_id: str | None = None, status: list[Status] | None = None, day: str | None = None) -> list[Recipe]:
        q, args = "SELECT clips.data FROM clips JOIN streams ON streams.id = clips.stream_id WHERE 1=1", []
        if stream_id:
            q += " AND clips.stream_id=?"; args.append(stream_id)
        if day:
            q += " AND streams.day=?"; args.append(day)
        if status:
            q += f" AND clips.status IN ({','.join('?' * len(status))})"; args += [s.value for s in status]
        q += " ORDER BY clips.created DESC"
        with self.conn() as c:
            return [Recipe.model_validate_json(r["data"]) for r in c.execute(q, args).fetchall()]

    def feedback_examples(self, limit: int = 12) -> list[dict]:
        """Freigegebene und abgelehnte Clips als Lernbeispiele für den Prompt."""
        with self.conn() as c:
            rows = c.execute("SELECT data FROM clips WHERE status IN ('approved','published','rejected') ORDER BY updated DESC LIMIT ?",
                             (limit,)).fetchall()
        out = []
        for row in rows:
            r = Recipe.model_validate_json(row["data"])
            out.append({"titel": r.title, "hook": r.hook_text, "dauer_s": round(r.output_duration()),
                        "ergebnis": "abgelehnt" if r.status == Status.rejected else "freigegeben",
                        "grund": r.reject_reason or "", "begruendung": r.reason})
        return out

    # ---------- Jobs, Ereignisse, Kosten ----------
    def job(self, kind: str, label: str) -> int:
        now = time.time()
        with self.conn() as c:
            return c.execute("INSERT INTO jobs(kind,label,status,created,updated) VALUES (?,?,?,?,?)",
                             (kind, label, "queued", now, now)).lastrowid

    def job_update(self, jid: int, status: str | None = None, progress: float | None = None, error: str | None = None) -> None:
        sets, args = ["updated=?"], [time.time()]
        if status is not None:
            sets.append("status=?"); args.append(status)
        if progress is not None:
            sets.append("progress=?"); args.append(progress)
        if error is not None:
            sets.append("error=?"); args.append(error)
        with self.conn() as c:
            c.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", (*args, jid))

    def jobs(self, active_only: bool = True, limit: int = 20) -> list[dict]:
        q = "SELECT * FROM jobs" + (" WHERE status IN ('queued','running')" if active_only else "") + " ORDER BY id DESC LIMIT ?"
        with self.conn() as c:
            return [dict(r) for r in c.execute(q, (limit,)).fetchall()]

    def event(self, text: str, level: str = "info") -> None:
        with self.conn() as c:
            c.execute("INSERT INTO events(t, level, text) VALUES (?,?,?)", (time.time(), level, text))

    def events(self, limit: int = 50) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]

    def add_cost(self, model: str, inp: int, out: int, usd: float) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO costs VALUES (?,?,?,?,?)", (time.time(), model, inp, out, usd))

    def cost_today(self) -> float:
        start = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        with self.conn() as c:
            return c.execute("SELECT COALESCE(SUM(usd),0) AS s FROM costs WHERE t>=?", (start,)).fetchone()["s"]

    def export_stream(self, sid: str) -> dict:
        with self.conn() as c:
            stream = dict(c.execute("SELECT * FROM streams WHERE id=?", (sid,)).fetchone() or {})
            words = [dict(r) for r in c.execute("SELECT * FROM words WHERE stream_id=? ORDER BY t0", (sid,))]
            signals = [dict(r) for r in c.execute("SELECT * FROM signals WHERE stream_id=? ORDER BY t", (sid,))]
            clips = [json.loads(r["data"]) for r in c.execute("SELECT data FROM clips WHERE stream_id=?", (sid,))]
        return {"stream": stream, "words": words, "signals": signals, "clips": clips}
