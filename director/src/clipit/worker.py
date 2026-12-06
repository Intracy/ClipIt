"""Der Clip-Director: verbindet Aufnahme-Index, Transkript, Signale, Claude, Render und Review.

Alles läuft in einem asyncio-Prozess. Rechenintensives (Whisper, FFmpeg, Claude) läuft in
Threads; Transkription und Render haben je eine eigene Warteschlange, damit ein langer
Render nie die Live-Transkription aufhält.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import time
from pathlib import Path
from typing import Awaitable, Callable

from . import media
from .archive import ArchiveError, archive_stream, ready_to_archive
from .config import Settings
from .db import DB
from .highlights import prompts
from .highlights.claude import BudgetExceeded, ClaudeSelector
from .highlights.selector import MANUAL, apply_budget, dedupe
from .ingest.segments import cut_for, scan_track
from .ingest.sync import tone_onset
from .metrics import Metrics
from .models import Candidate, CaptionWord, Layout, Range, Recipe, Signal, Source, Status
from .notify import Notifier
from .render import qa
from .render.ffmpeg_render import TrackSource, render, thumbnail
from .signals.loudness import peaks
from .signals.voice import VoiceTrigger
from .transcribe.live import transcribe_range, transcribe_segment
from .transcribe.whisper import Transcriber

log = logging.getLogger(__name__)


class Director:
    def __init__(self, cfg: Settings, db: DB | None = None, broadcast: Callable[[dict], Awaitable[None]] | None = None):
        self.cfg = cfg
        cfg.ensure_dirs()
        self.db = db or DB(cfg.paths.path("db"))
        self.broadcast = broadcast
        self.rec_root = cfg.paths.path("recordings")
        self.work = cfg.paths.path("work")
        self.metrics = Metrics(self.rec_root, cfg.mediamtx.api)
        self.notifier = Notifier(cfg.notify, dashboard_url=f"http://{cfg.server.public_host}:{cfg.server.port}")
        prices = {k: tuple(v) for k, v in cfg.claude.prices.items()}
        self.selector = ClaudeSelector(cfg.claude, cfg.render, self.db, prices)
        self.live_tx = Transcriber(cfg.transcribe.backend, cfg.transcribe.live_model, cfg.transcribe.language)
        self.final_tx = Transcriber(cfg.transcribe.backend, cfg.transcribe.final_model, cfg.transcribe.language)
        self.voice = VoiceTrigger(cfg.transcribe.voice_phrases, cfg.moment.voice_cooldown_s,
                                  speaker=cfg.tracks.main_speaker)
        self.stop = asyncio.Event()
        self.render_q: asyncio.Queue[str] = asyncio.Queue()
        self.moments: list[Signal] = []
        self.baselines: dict[str, float | None] = {}
        self.sync_requested: float | None = None
        self.synced: set[str] = set()
        self.last_window = 0.0
        self.stage = "Bereit"
        self.twitch = None
        self.chat_meter = None
        from .connections import Monitor
        from .inputs import InputMonitor

        self.monitor = Monitor(cfg, self)
        self.inputs = InputMonitor(cfg, self)
        self.stopping = False
        self.obs = None
        self.tx_lock = asyncio.Lock()

    # ------------------------------------------------------------------ Hilfen
    @property
    def tracks(self) -> dict[str, str]:
        return self.cfg.tracks.all()

    def video_roles(self) -> list[str]:
        """Spuren mit Bild (für Layouts wählbar): Facecam, Game und zusätzliche Video-ISOs."""
        return [r for r in self.tracks if r != "guests" and not self.cfg.tracks.audio_only(r)]

    def tx_roles(self) -> list[tuple[str, str]]:
        """Spuren fürs Transkript mit Sprechername: alle ISOs (fest und zusätzlich) mit „transkribieren“."""
        t = self.cfg.tracks
        return [(r, c.speaker) for r, c in t.core.items() if c.transcribe] + \
            [(e.id, e.speaker) for e in t.extra if e.transcribe]

    def sid(self) -> str | None:
        row = self.db.current_stream()
        return row["id"] if row else None

    async def emit(self, kind: str, **data) -> None:
        if self.broadcast:
            try:
                await self.broadcast({"type": kind, **data})
            except Exception:  # noqa: BLE001 – Dashboard darf den Director nie stören
                pass

    async def log(self, text: str, level: str = "info") -> None:
        self.db.event(text, level)
        log.log(logging.WARNING if level == "warn" else logging.INFO, text)
        await self.emit("event", text=text, level=level, t=time.time())

    def sources(self, sid: str, span: Range) -> dict[str, TrackSource]:
        offsets = self.db.offsets(sid)
        out = {}
        for role, path in self.tracks.items():
            segs = [dict(s) for s in self.db.segments(path, span.start - 15, span.end + 15)]
            if segs:
                video = role != "guests" and not self.cfg.tracks.audio_only(role)
                out[role] = TrackSource(segs, offsets.get(role, 0.0), video=video)
        return out

    # ------------------------------------------------------------------ Aufnahme-Index
    async def ingest_loop(self) -> None:
        stale = self.cfg.stream.segment_s * 3
        while not self.stop.is_set():
            try:
                await asyncio.to_thread(self.scan_once, stale)
                await self.check_stream_end()
            except Exception as e:  # noqa: BLE001
                await self.log(f"Aufnahme-Index: {e}", "warn")
            await asyncio.sleep(3)

    def scan_once(self, stale: float) -> int:
        known = self.db.known_segments()
        new = 0
        for role, path in self.tracks.items():
            for seg in scan_track(self.rec_root, path, stale):
                key = str(seg.path)
                if key in known and (known[key] is not None or seg.t1 is None):
                    continue
                sid = self.db.stream_for(seg.t0, self.cfg.stream.end_after_s)
                if self.db.add_segment(key, path, sid, seg.t0, seg.t1):
                    new += 1
        return new

    async def check_stream_end(self) -> None:
        sid = self.sid()
        if not sid:
            return
        _, last = self.db.stream_bounds(sid)
        if last and time.time() - last > self.cfg.stream.end_after_s:
            self.db.end_stream(sid, last)
            self.stage = "Endabgleich"
            await self.log(f"Stream {sid} beendet, Endabgleich startet")
            asyncio.create_task(self.final_pass(sid))

    async def stream_stopped(self) -> None:
        """OBS meldet Streamende: ISO-Eingänge trennen, Aufnahme abschließen, Stream beenden, Endabgleich."""
        sid = self.sid()
        if not self.cfg.stream.stop_with_obs or not sid or self.stopping:
            return
        self.stopping = True
        try:
            await self.log("Stream in OBS gestoppt – Aufnahme und ISO-Eingänge werden beendet")
            await asyncio.sleep(4)                          # letzte Daten von Source Record ankommen lassen
            await self.inputs.stop_previews()
            kicked = await self.inputs.kick_publishers()
            if kicked:
                await self.log(f"ISO-Eingänge getrennt: {', '.join(kicked)}")
            await asyncio.sleep(2)                          # MediaMTX schließt das letzte Segment
            await asyncio.to_thread(self.scan_once, 1.0)
            _, last = self.db.stream_bounds(sid)
            self.db.end_stream(sid, last or time.time())
            self.stage = "Endabgleich"
            await self.log(f"Stream {sid} beendet, Endabgleich startet")
            asyncio.create_task(self.final_pass(sid))
        finally:
            self.stopping = False

    # ------------------------------------------------------------------ Sync
    async def request_sync(self) -> None:
        """Vom OBS-Streamstart ausgelöst: Sync-Medienquelle nach kurzer Pause abspielen."""
        await asyncio.sleep(8)
        if self.obs:
            await self.obs.play_sync()
            self.sync_requested = time.time()
            await self.log("Sync-Signal abgespielt")

    def measure_sync(self, sid: str, around: float) -> dict[str, float]:
        onsets = {}
        t_from, dur = around - 4, 20.0
        for role, path in self.tracks.items():
            segs = self.db.segments(path, t_from, t_from + dur)
            cut = cut_for(segs, t_from, t_from + dur, self.work / sid, f"sync_{role}")
            if not cut:
                continue
            try:
                pcm = media.read_pcm(cut.concat, start=cut.offset, dur=dur)
            except media.MediaError:
                continue
            on = tone_onset(pcm)
            if on is not None:
                onsets[role] = t_from + on
        if "facecam" not in onsets:
            return {}
        return {role: round(onsets["facecam"] - t, 3) for role, t in onsets.items()}

    async def sync_loop(self) -> None:
        while not self.stop.is_set():
            await asyncio.sleep(5)
            sid = self.sid()
            if not sid or sid in self.synced or not self.sync_requested:
                continue
            if time.time() - self.sync_requested < 30:
                continue
            corr = await asyncio.to_thread(self.measure_sync, sid, self.sync_requested)
            self.synced.add(sid)
            if not corr:
                await self.log("Sync-Signal nicht gefunden, Spuren bleiben auf Wanduhr", "warn")
                continue
            for role, value in corr.items():
                self.db.set_offset(sid, role, value)
            txt = ", ".join(f"{k} {v * 1000:+.0f} ms" for k, v in corr.items() if k != "facecam")
            await self.log(f"Sync gemessen: {txt or 'nur Facecam'}")

    # ------------------------------------------------------------------ Transkript und Signale
    async def transcribe_loop(self) -> None:
        while not self.stop.is_set():
            did = False
            for role, speaker in self.tx_roles():
                path = self.tracks[role]
                for seg in self.db.untranscribed(path)[:6]:
                    sid = seg["stream_id"]
                    off = self.db.offsets(sid).get(role, 0.0)
                    try:
                        async with self.tx_lock:
                            words = await asyncio.to_thread(transcribe_segment, self.live_tx, self.db, sid, seg, role,
                                                            speaker, self.work / sid, off)
                    except Exception as e:  # noqa: BLE001
                        await self.log(f"Transkription {Path(seg['path']).name}: {e}", "warn")
                        words = []
                    self.db.add_words(sid, words, "live")
                    self.db.mark_segment(seg["path"], "transcribed")
                    did = True
                    if role == "facecam":
                        for t in self.voice.check(words):
                            await self.add_moment(Signal(t=t, kind="voice", note="Sprachbefehl"), sid)
                    if words:
                        await self.emit("words", stream=sid, words=[w.model_dump() for w in words[-12:]])
            for role in ("facecam", "game"):
                for seg in self.db.unanalyzed(self.tracks[role])[:6]:
                    await asyncio.to_thread(self.analyze_loudness, seg, role)
                    did = True
            if not did:
                await asyncio.sleep(2)

    def analyze_loudness(self, seg, role: str) -> None:
        try:
            pcm = media.read_pcm(seg["path"])
        except media.MediaError:
            pcm = None
        if pcm is not None and len(pcm):
            sigs, self.baselines[role] = peaks(pcm, seg["t0"], f"loud_{'mic' if role == 'facecam' else 'game'}",
                                               self.baselines.get(role))
            self.db.add_signals(seg["stream_id"], sigs)
        self.db.mark_segment(seg["path"], "analyzed")

    # ------------------------------------------------------------------ Auslöser
    async def trigger(self, source: Source, t: float | None = None, note: str = "") -> None:
        """Stream Deck, Dashboard oder Sprachbefehl: Moment merken, Twitch-Marker setzen."""
        sid = self.sid()
        if not sid:
            await self.log("Auslöser ignoriert: kein Stream aktiv", "warn")
            return
        t = t or time.time()
        await self.add_moment(Signal(t=t, kind=source.value, note=note or source.value), sid)
        if self.twitch and self.twitch.configured and source == Source.deck:
            await self.twitch.create_marker(f"ClipIt {time.strftime('%H:%M:%S', time.localtime(t))}")

    async def add_moment(self, sig: Signal, sid: str) -> None:
        self.db.add_signals(sid, [sig])
        self.moments.append(sig)
        label = {"chat_spike": "Chat-Ausbruch", "deck": "Stream Deck", "voice": "Sprachbefehl",
                 "viewer_clip": "Zuschauer-Clip"}.get(sig.kind, sig.kind)
        await self.log(f"Moment markiert ({label}) um {time.strftime('%H:%M:%S', time.localtime(sig.t))}"
                       + (f": {sig.note[:80]}" if sig.kind == "chat_spike" else ""))

    async def moment_loop(self) -> None:
        while not self.stop.is_set():
            await asyncio.sleep(2)
            sid = self.sid()
            for m in list(self.moments):
                msid = sid or self.db.streams()[0]["id"]
                covered = self.db.last_word_time(msid) or 0
                end = m.t + (m.value if m.kind == "viewer_clip" else 0)
                if covered < end + self.cfg.moment.after_s and time.time() - m.t < 600 and sid:
                    continue
                self.moments.remove(m)
                try:
                    await self.handle_moment(msid, m)
                except Exception as e:  # noqa: BLE001
                    await self.log(f"Moment konnte nicht verarbeitet werden: {e}", "warn")

    async def handle_moment(self, sid: str, m: Signal) -> None:
        source = {"deck": Source.deck, "voice": Source.voice, "viewer_clip": Source.viewer,
                  "chat_spike": Source.chat}.get(m.kind, Source.manual)
        if source == Source.chat:
            await self.handle_chat_moment(sid, m)
            return
        anchor = m.t + (m.value if m.kind == "viewer_clip" else 0)
        t0, t1 = anchor - self.cfg.moment.before_s, anchor + self.cfg.moment.after_s
        st = self.db.get_stream(sid)
        cands: list[Candidate] = []
        extra_reason = ""
        try:
            words = self.db.words(sid, t0, t1)
            if m.kind == "viewer_clip":
                creator, title, exact, url = (m.note.split(" twitch-clip:")[0].split("|") + ["", "", "", ""])[:4]
                task = prompts.VIEWER_TASK.format(creator=creator, titel=title, a=prompts.fmt_t(m.t - st["started"]),
                                                  b=prompts.fmt_t(anchor - st["started"]),
                                                  genau="" if exact == "genau" else " (Lage geschätzt, ±5 s)")
                ids = " ".join(f"twitch-clip:{x.split()[0]}" for x in m.note.split("twitch-clip:")[1:])
                extra_reason = f"Zuschauer-Clip von {creator}: „{title}“ {url} {ids} "
            else:
                task = prompts.MOMENT_TASK.format(t=prompts.fmt_t(anchor - st["started"]), quelle=m.note or m.kind)
            cands = await asyncio.to_thread(self.selector.candidates, task, words, self.db.signals(sid, t0, t1),
                                            st["started"], source, self.cfg.claude.model_live,
                                            self.db.feedback_examples(), st["game"])
        except BudgetExceeded as e:
            await self.log(str(e), "warn")
        except Exception as e:  # noqa: BLE001
            await self.log(f"Claude-Auswahl fehlgeschlagen ({e}), nehme Standardfenster", "warn")
        if not cands:
            cands = [Candidate(start=anchor - 30, end=anchor + 5, title=f"Moment {time.strftime('%H:%M', time.localtime(anchor))}",
                               score=50, reason="Standardfenster ohne KI-Auswahl", source=source)]
        for c in cands[:1]:
            c.source = source
            if extra_reason:
                c.reason = f"{extra_reason}· {c.reason}"
            r = await self.create_clip(sid, c)
            self.db.add_moment(sid, c, "clip", r.id)
            await self.emit("moments", stream_id=sid)

    async def handle_chat_moment(self, sid: str, m: Signal) -> None:
        """Chat-Ausbruch: Claude sucht die Ursache. Kein Clip, wenn der Moment nicht trägt."""
        t0, t1 = m.t - self.cfg.moment.before_s, m.t + self.cfg.moment.after_s
        st = self.db.get_stream(sid)
        task = prompts.CHAT_TASK.format(t=prompts.fmt_t(m.t + self.cfg.chat.delay_s - st["started"]), notiz=m.note)
        try:
            cands = await asyncio.to_thread(self.selector.candidates, task, self.db.words(sid, t0, t1),
                                            self.db.signals(sid, t0, t1), st["started"], Source.chat,
                                            self.cfg.claude.model_live, self.db.feedback_examples(), st["game"])
        except BudgetExceeded as e:
            await self.log(str(e), "warn")
            return
        except Exception as e:  # noqa: BLE001
            await self.log(f"Chat-Moment nicht ausgewertet: {e}", "warn")
            return
        existing = self.db.clips(stream_id=sid)
        found = cands[:1]
        for c in found:
            c.reason = f"Chat: {m.note[:120]} · {c.reason}"
        unique = dedupe(found, existing)
        auto_count = sum(1 for r in existing if r.source not in MANUAL)
        # Chat-Ausbrüche dürfen etwas unter dem Mindest-Score liegen: der Chat hat schon „abgestimmt“.
        min_score = self.cfg.claude.min_score - 10
        kept = apply_budget(unique, auto_count, self.cfg.claude.budget_per_stream + 3, min_score)
        if not kept:
            await self.log("Chat-Ausbruch geprüft: kein eigener Clip (doppelt, zu schwach oder Budget voll)")
        await self.keep_moments(sid, found, unique, kept, min_score)

    async def twitch_loop(self) -> None:
        from .signals.twitch import Twitch

        tw = Twitch(self.cfg.twitch.broadcaster_login)
        if not tw.configured:
            await self.log("Twitch nicht eingerichtet (Zugangsdaten fehlen) – Zuschauer-Clips aus", "warn")
            return
        try:
            await tw.init()
        except Exception as e:  # noqa: BLE001
            await self.log(f"Twitch-Anmeldung fehlgeschlagen: {e}", "warn")
            return
        self.twitch = tw
        seen: set[str] = {r.reason.split("twitch-clip:")[1].split()[0] for r in self.db.clips()
                          if "twitch-clip:" in r.reason}

        async def on_signal(sig: Signal) -> None:
            sid = self.sid()
            if not sid:
                return
            if sig.kind == "chat_spike" and self.cfg.chat.trigger:
                await self.add_moment(sig, sid)
            else:
                self.db.add_signals(sid, [sig])

        if self.cfg.chat.enabled:
            from .signals.chat import ChatMeter

            self.chat_meter = ChatMeter(self.cfg.chat)
        asyncio.create_task(tw.eventsub(on_signal, self.stop, self.chat_meter))
        twitch_started: float | None = None
        while not self.stop.is_set():
            st = self.clip_watch_stream()
            if st:
                sid = st["id"]
                try:
                    if self.sid() == sid:
                        twitch_started = await tw.stream_started() or twitch_started
                        if not st["game"]:
                            game = await tw.game()
                            self.db.set_stream_game(sid, game, self.preset_for(game))
                    for c in await tw.clips_since(st["started"] - 60, twitch_started, self.cfg.twitch.latency_s):
                        if c["id"] in seen:
                            continue
                        seen.add(c["id"])
                        await self.add_viewer_clip(sid, c)
                except Exception as e:  # noqa: BLE001
                    log.warning("Twitch: %s", e)
            await asyncio.sleep(self.cfg.twitch.poll_clips_s)

    def clip_watch_stream(self):
        """Laufender Stream oder der letzte, solange er jünger als clips_after_end_h und nicht archiviert ist."""
        rows = self.db.streams()
        if not rows:
            return None
        st = rows[0]
        if st["ended"] is None:
            return st
        if not st["archived"] and time.time() - st["ended"] < self.cfg.twitch.clips_after_end_h * 3600:
            return st
        return None

    async def add_viewer_clip(self, sid: str, c: dict) -> None:
        """Zuschauer-Clip: als Moment vormerken. Mehrere Clips vom selben Moment werden zusammengefasst."""
        for r in self.db.clips(stream_id=sid):
            if r.source == Source.viewer and Candidate(start=r.main.start, end=r.main.end).overlap(
                    Candidate(start=c["start"], end=c["end"])) > 0.3:
                r.reason += f" · auch geclippt von {c['creator']} twitch-clip:{c['id']} "
                r.score = min(100, r.score + 5)
                self.db.save_clip(r)
                await self.log(f"Zuschauer-Clip von {c['creator']} passt zu „{r.title}“ – zusammengefasst")
                return
        for m in self.moments:
            if m.kind == "viewer_clip" and abs(m.t - c["start"]) < 20:
                m.note += f" | auch {c['creator']} twitch-clip:{c['id']}"
                return
        note = (f"{c['creator']}|{c['title']}|{'genau' if c['exact'] else 'geschätzt'}|{c['url']}"
                f" twitch-clip:{c['id']}")
        await self.add_moment(Signal(t=c["start"], kind="viewer_clip", value=c["end"] - c["start"], note=note[:400]), sid)

    def preset_for(self, game: str) -> str:
        g = game.lower()
        for name, preset in self.cfg.layouts.items():
            if preset.match and any(k.lower() in g for k in preset.match):
                return name
        return "default"

    async def obs_loop(self) -> None:
        from .signals.obs import Obs

        if not self.cfg.obs.host:
            await self.log("IP des Streaming-PC fehlt (Setup → Streaming-PC) – OBS-Fernsteuerung und Sync-Blitz aus", "warn")
            return
        self.obs = Obs(self.cfg.obs.ws_url, self.cfg.obs.sync_media_source)

        async def on_signal(sig: Signal) -> None:
            sid = self.sid()
            if sid:
                self.db.add_signals(sid, [sig])

        await self.obs.run(on_signal, self.request_sync, self.stop, self.stream_stopped)

    # ------------------------------------------------------------------ Automatische Auswahl
    async def window_loop(self) -> None:
        interval = self.cfg.claude.interval_minutes * 60
        while not self.stop.is_set():
            await asyncio.sleep(15)
            sid = self.sid()
            if not sid or time.time() - self.last_window < interval:
                continue
            end = self.db.last_word_time(sid)
            st = self.db.get_stream(sid)
            if not end or end - st["started"] < 120:
                continue
            self.last_window = time.time()
            start = max(st["started"], end - self.cfg.claude.window_minutes * 60)
            self.stage = "Highlight-Suche"
            try:
                await self.select(sid, start, end, Source.auto, self.cfg.claude.model_live,
                                  prompts.WINDOW_TASK, n=3)
            except BudgetExceeded as e:
                await self.log(str(e), "warn")
            except Exception as e:  # noqa: BLE001
                await self.log(f"Highlight-Suche fehlgeschlagen: {e}", "warn")
            self.stage = "Live"

    async def select(self, sid: str, start: float, end: float, source: Source, model: str, template: str, n: int) -> int:
        st = self.db.get_stream(sid)
        existing = self.db.clips(stream_id=sid)
        ex_txt = "\n".join(f"- [{prompts.fmt_t(r.main.start - st['started'])}] {r.title}" for r in existing) or "(keine)"
        words = self.db.words(sid, start, end)
        if len(words) < 20:
            return 0
        task = template.format(n=n, existing=ex_txt)
        cands = await asyncio.to_thread(self.selector.candidates, task, words, self.db.signals(sid, start, end),
                                        st["started"], source, model, self.db.feedback_examples(), st["game"])
        found = cands
        unique = dedupe(found, existing)
        auto_count = sum(1 for r in existing if r.source not in MANUAL)
        budget = self.cfg.claude.budget_per_stream + (self.cfg.claude.budget_per_stream // 2 if source == Source.final else 0)
        kept = apply_budget(unique, auto_count, budget, self.cfg.claude.min_score)
        await self.keep_moments(sid, found, unique, kept, self.cfg.claude.min_score)
        return len(kept)

    async def keep_moments(self, sid: str, found: list[Candidate], unique: list[Candidate],
                           kept: list[Candidate], min_score: int) -> None:
        """Alle Vorschläge von Claude für die Highlights-Seite merken; die behaltenen werden Clips."""
        u, k = {id(c) for c in unique}, {id(c) for c in kept}
        for c in found:
            if id(c) in k:
                r = await self.create_clip(sid, c)
                self.db.add_moment(sid, c, "clip", r.id)
            else:
                status = "duplicate" if id(c) not in u else "weak" if c.score < min_score else "budget"
                self.db.add_moment(sid, c, status)
        if found:
            await self.emit("moments", stream_id=sid)

    async def clip_from_moment(self, mid: int) -> Recipe:
        """Button „Clip erstellen“ auf der Highlights-Seite. Zählt als manueller Clip (nicht im Budget)."""
        row = self.db.moment(mid)
        if not row:
            raise KeyError(mid)
        if row["clip_id"] and self.db.clip(row["clip_id"]):
            return self.db.clip(row["clip_id"])
        c = Candidate.model_validate_json(row["data"])
        c.source = Source.manual
        r = await self.create_clip(row["stream_id"], c)
        self.db.set_moment_clip(mid, r.id)
        await self.emit("moments", stream_id=row["stream_id"])
        return r

    # ------------------------------------------------------------------ Rezept und Render
    def captions_for(self, sid: str, span: Range) -> list[CaptionWord]:
        return [CaptionWord(t0=w.t0, t1=w.t1, text=w.text, speaker=w.speaker)
                for w in self.db.words(sid, span.start - 0.5, span.end + 0.5)]

    async def create_clip(self, sid: str, c: Candidate) -> Recipe:
        st = self.db.get_stream(sid)
        preset = self.cfg.layout(st["preset"] if st else None)
        r = Recipe(stream_id=sid, source=c.source, main=Range(start=c.start, end=c.end),
                   cold_open=Range(start=c.hook_start, end=c.hook_end) if c.cold_open and c.hook_start and c.hook_end else None,
                   layout=c.layout, preset=st["preset"] if st else "default",
                   facecam_crop=preset.facecam_crop, game_crop=preset.game_crop,
                   title=c.title, hook_text=c.hook_text, score=c.score, reason=c.reason)
        r.captions = self.captions_for(sid, r.span())
        self.db.save_clip(r)
        await self.log(f"Neuer Clip: „{r.title}“ ({r.output_duration():.0f} s, Score {r.score})")
        await self.render_q.put(r.id)
        await self.emit("clip", clip=r.model_dump())
        return r

    async def render_loop(self) -> None:
        for r in self.db.clips(status=[Status.pending, Status.rendering]):
            await self.render_q.put(r.id)
        while not self.stop.is_set():
            cid = await self.render_q.get()
            r = self.db.clip(cid)
            if not r or r.status not in (Status.pending, Status.rendering):
                continue
            await self.render_clip(r)

    async def render_clip(self, r: Recipe) -> None:
        jid = self.db.job("render", r.title or r.id)
        self.db.job_update(jid, status="running")
        r.status = Status.rendering
        self.db.save_clip(r)
        await self.emit("clip", clip=r.model_dump())
        out_dir = self.cfg.paths.path("clips") / r.stream_id
        out = out_dir / f"{r.id}_v{r.version}.mp4"
        work = self.work / r.stream_id / r.id
        try:
            # Material muss vollständig aufgezeichnet sein
            for _ in range(60):
                last = self.db.last_segment_time() or 0
                if last >= r.span().end + 1 or self.db.get_stream(r.stream_id)["ended"]:
                    break
                await asyncio.sleep(5)
            srcs = self.sources(r.stream_id, r.span())
            await asyncio.to_thread(render, r, srcs, self.cfg.render, work, out, self.cfg.tracks.extra)
            result = await asyncio.to_thread(qa.check, out, r.output_duration(), self.cfg.render.max_seconds,
                                             self.cfg.render.width, self.cfg.render.height)
            if self.cfg.claude.vision_qa and result["ok"]:
                try:
                    self.selector._check_budget()
                    result["vision"] = await asyncio.to_thread(qa.vision_check, self.selector.client,
                                                               self.cfg.claude.model_live, out, work, self.selector.record)
                    if not result["vision"]["ok"]:
                        result["warnings"] += result["vision"]["hinweise"]
                except Exception as e:  # noqa: BLE001
                    result["warnings"].append(f"Sichtprüfung nicht möglich: {e}")
            thumb = out.with_suffix(".jpg")
            await asyncio.to_thread(thumbnail, out, thumb, min(1.0, r.output_duration() / 2))
            old = r.output
            r.output, r.thumbnail, r.qa = str(out), str(thumb), result
            r.status = Status.ready if result["ok"] else Status.failed
            if old and old != r.output:
                Path(old).unlink(missing_ok=True)
                Path(old).with_suffix(".jpg").unlink(missing_ok=True)
            self.db.job_update(jid, status="done", progress=1)
            if r.status == Status.ready:
                self.notifier.queue(f"• {r.title} ({r.output_duration():.0f} s)")
        except Exception as e:  # noqa: BLE001
            r.status = Status.failed
            r.qa = {"ok": False, "issues": [str(e)[-400:]], "warnings": []}
            self.db.job_update(jid, status="error", error=str(e)[-400:])
            await self.log(f"Render „{r.title}“ fehlgeschlagen: {str(e)[-200:]}", "warn")
        self.db.save_clip(r)
        await self.emit("clip", clip=r.model_dump())

    # ------------------------------------------------------------------ Review-Aktionen
    async def approve(self, cid: str) -> Recipe:
        r = self.db.clip(cid)
        if not r or not r.output:
            raise ValueError("Clip nicht gerendert")
        ready = self.cfg.paths.path("ready") / time.strftime("%Y-%m-%d")
        ready.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in (r.title or r.id)).strip()[:60]
        shutil.copy2(r.output, ready / f"{safe} [{r.id}].mp4")
        (ready / f"{safe} [{r.id}].txt").write_text(f"{r.title}\n\n{r.hook_text}\n", encoding="utf-8")
        r.status = Status.approved
        self.db.save_clip(r)
        await self.emit("clip", clip=r.model_dump())
        return r

    async def reject(self, cid: str, reason: str = "") -> Recipe:
        r = self.db.clip(cid)
        if not r:
            raise ValueError("Clip unbekannt")
        r.status, r.reject_reason = Status.rejected, reason or None
        self.db.save_clip(r)
        await self.emit("clip", clip=r.model_dump())
        return r

    async def update(self, cid: str, changes: dict) -> Recipe:
        """Änderung aus Editor oder Feed: Rezept anpassen und neu rendern."""
        r = self.db.clip(cid)
        if not r:
            raise ValueError("Clip unbekannt")
        data = r.model_dump()
        allowed = {"main", "cold_open", "layout", "title", "hook_text", "captions", "captions_enabled",
                   "speaker_colors", "facecam_crop", "game_crop", "panel_tracks"}
        data.update({k: v for k, v in changes.items() if k in allowed})
        new = Recipe.model_validate(data)
        if "panel_tracks" in changes:
            video = set(self.video_roles())
            for slot, role in new.panel_tracks.items():
                if slot not in ("facecam", "game") or role not in video:
                    raise ValueError(f"Spur „{role}“ hat kein Bild und kann nicht als {slot} gewählt werden")
            if new.layout.value == "split" and new.panel_tracks.get("facecam", "facecam") == new.panel_tracks.get("game", "game"):
                raise ValueError("Oben und unten dieselbe Spur – für ein Bild „Nur Facecam“ wählen")
            new.panel_tracks = {k: v for k, v in new.panel_tracks.items() if v != k}
        if "captions" not in changes and ("main" in changes or "cold_open" in changes):
            new.captions = self.captions_for(new.stream_id, new.span())
        if new.output_duration() > self.cfg.render.max_seconds + 0.01:
            raise ValueError(f"Clip wäre {new.output_duration():.1f} s lang (max. {self.cfg.render.max_seconds:.0f} s)")
        new.version += 1
        new.status = Status.pending
        self.db.save_clip(new)
        await self.render_q.put(new.id)
        await self.emit("clip", clip=new.model_dump())
        return new

    async def manual_clip(self, sid: str, start: float, end: float, layout: str = "split", title: str = "") -> Recipe:
        c = Candidate(start=start, end=min(end, start + self.cfg.render.max_seconds), layout=Layout(layout),
                      title=title or "Manueller Clip", score=0, source=Source.manual)
        return await self.create_clip(sid, c)

    # ------------------------------------------------------------------ Endabgleich
    async def final_pass(self, sid: str) -> None:
        jid = self.db.job("final", f"Endabgleich {sid}")
        self.db.job_update(jid, status="running")
        st = self.db.get_stream(sid)
        try:
            # 1. Sauberes Transkript mit großem Modell, in 10-Minuten-Blöcken
            if self.cfg.transcribe.final_model and self.cfg.transcribe.final_model != self.cfg.transcribe.live_model:
                self.db.delete_words(sid, "final")
                offsets = self.db.offsets(sid)
                for role, speaker in self.tx_roles():
                    path = self.tracks[role]
                    a, b = self.db.stream_bounds(sid, path)
                    if a is None:
                        continue
                    t = a
                    while t < b:
                        t_end = min(b, t + 600)
                        segs = self.db.segments(path, t - 1, t_end + 1)
                        async with self.tx_lock:
                            words = await asyncio.to_thread(transcribe_range, self.final_tx, segs, t, t_end,
                                                            self.work / sid, role, speaker, None, offsets.get(role, 0.0))
                        self.db.add_words(sid, words, "final")
                        t = t_end
                        self.db.job_update(jid, progress=0.6 * (t - a) / max(1, b - a))
                # Untertitel offener Clips aktualisieren
                for r in self.db.clips(stream_id=sid, status=[Status.ready, Status.failed]):
                    r.captions = self.captions_for(sid, r.span())
                    r.version += 1
                    r.status = Status.pending
                    self.db.save_clip(r)
                    await self.render_q.put(r.id)
            # 2. Zweite Auswahl über den ganzen Stream in Stundenblöcken
            a, b = self.db.stream_bounds(sid, self.tracks["facecam"])
            added = 0
            if a is not None:
                t = a
                while t < b:
                    t_end = min(b, t + 3600)
                    try:
                        added += await self.select(sid, t, t_end, Source.final, self.cfg.claude.model_final,
                                                   prompts.FINAL_TASK, n=4)
                    except BudgetExceeded as e:
                        await self.log(str(e), "warn")
                        break
                    except Exception as e:  # noqa: BLE001
                        await self.log(f"Endabgleich-Auswahl {prompts.fmt_t(t - a)} fehlgeschlagen: {e}", "warn")
                    t = t_end
            self.db.job_update(jid, status="done", progress=1)
            n = len(self.db.clips(stream_id=sid))
            await self.log(f"Endabgleich fertig: {added} zusätzliche Clips, {n} insgesamt")
            self.notifier.flush(force=True)
            self.notifier.send("Stream ausgewertet", f"{n} Clips warten im Review ({st['game'] or sid})", tags="checkered_flag")
        except Exception as e:  # noqa: BLE001
            self.db.job_update(jid, status="error", error=str(e)[-400:])
            await self.log(f"Endabgleich fehlgeschlagen: {e}", "warn")
        self.stage = "Bereit"

    # ------------------------------------------------------------------ Archiv
    async def archive_loop(self) -> None:
        """Einmal pro Stunde: fertig entschiedene Streams vom Vortag oder älter archivieren."""
        while not self.stop.is_set():
            await asyncio.sleep(3600)
            today = time.strftime("%Y-%m-%d")
            for st in self.db.streams():
                if st["archived"] or st["day"] >= today:
                    continue
                ok, _ = ready_to_archive(self.db, st["id"])
                if ok:
                    await self.archive(st["id"])

    async def archive(self, sid: str, force: bool = False) -> str:
        jid = self.db.job("archive", f"Archiv {sid}")
        self.db.job_update(jid, status="running")
        try:
            dest = await asyncio.to_thread(archive_stream, self.db, self.cfg, sid, force,
                                           lambda p: self.db.job_update(jid, progress=p))
            self.db.job_update(jid, status="done", progress=1)
            await self.log(f"Archiviert nach {dest}")
            return str(dest)
        except ArchiveError as e:
            self.db.job_update(jid, status="error", error=str(e))
            await self.log(f"Archiv {sid}: {e}", "warn")
            raise

    # ------------------------------------------------------------------ Status
    def status(self) -> dict:
        sid = self.sid()
        st = self.db.get_stream(sid) if sid else None
        offsets = self.db.offsets(sid) if sid else {}
        transcript = self.transcript_state(sid) if sid else None
        lag = transcript["lag_s"] if transcript else None
        clips = self.db.clips(day=time.strftime("%Y-%m-%d"))
        return {
            "t": time.time(),
            "stage": "Live" if sid and self.stage == "Bereit" else self.stage,
            "stream": dict(st) if st else None,
            "system": self.metrics.system(),
            "inputs": self.inputs.snapshot(),
            "offsets_ms": {k: round(v * 1000) for k, v in offsets.items()},
            "transcript_lag_s": lag,
            "transcript": transcript,
            "main_speaker": self.cfg.tracks.main_speaker,
            "render_queue": self.render_q.qsize(),
            "jobs": self.db.jobs(),
            "clips": {s.value: sum(1 for c in clips if c.status == s) for s in Status},
            "review_open": len(self.db.clips(status=[Status.ready])),
            "cost_today_usd": round(self.db.cost_today(), 2),
            "budget_usd": self.cfg.claude.daily_cost_limit_usd,
            "obs": bool(self.obs and self.obs.connected),
            "twitch": bool(self.twitch),
            "moments_waiting": len(self.moments),
            "chat": self.chat_meter.snapshot() if self.chat_meter else None,
            "connections": self.monitor.snapshot(),
        }

    def transcript_state(self, sid: str) -> dict:
        """Wie weit das Live-Transkript hinter dem Live-Bild liegt.

        Gemessen am Ende des letzten fertig transkribierten Segments (nicht am letzten Wort – bei Stille
        entstehen keine Wörter, das Transkript ist trotzdem aktuell). Untergrenze ist die Segmentlänge
        (MediaMTX schreibt 10-s-Stücke) plus Rechenzeit."""
        now = time.time()
        roles = {self.tracks[r]: r for r, _ in self.tx_roles() if r in self.tracks}
        prog = self.db.transcript_progress(sid, list(roles))
        tracks = {}
        for path, p in prog.items():
            if p["newest"] is None or now - p["newest"] > 60:
                continue  # Spur kommt gerade nicht an – zählt nicht als Rückstand
            # Noch nichts fertig: Rückstand ab Beginn des ältesten wartenden Segments (≈ Streamstart)
            ref = p["done"] if p["done"] is not None else p["first"]
            tracks[roles[path]] = {"lag_s": round(now - ref, 1) if ref else None, "waiting": p["waiting"]}
        lags = [t["lag_s"] for t in tracks.values() if t["lag_s"] is not None]
        lw = self.db.last_word_time(sid)
        return {
            "lag_s": max(lags) if lags else None,
            "waiting": sum(t["waiting"] for t in tracks.values()),
            "tracks": tracks,
            "last_word_s": round(now - lw, 1) if lw else None,
            "segment_s": 10,
        }

    async def status_loop(self) -> None:
        while not self.stop.is_set():
            try:
                await self.emit("status", status=await asyncio.to_thread(self.status))
            except Exception as e:  # noqa: BLE001 – Status darf den Director nie anhalten
                log.warning("Status nicht ermittelbar: %s", e)
            self.notifier.flush()
            await asyncio.sleep(2)

    # ------------------------------------------------------------------ Start
    async def run(self) -> None:
        await self.log("ClipIt gestartet")
        tasks = [self.ingest_loop(), self.transcribe_loop(), self.sync_loop(), self.moment_loop(),
                 self.window_loop(), self.render_loop(), self.status_loop(), self.archive_loop(),
                 self.twitch_loop(), self.obs_loop(), self.monitor.run(self.stop),
                 self.inputs.run(self.stop), self.inputs.level_loop(self.emit, self.stop)]
        await asyncio.gather(*tasks)
