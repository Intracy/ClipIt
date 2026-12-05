"""ISO-Eingänge live beobachten: Vorschaubild, Audiopegel und Kennzahlen je Spur.

- Kennzahlen kommen aus der MediaMTX-API (Codec, Auflösung, Profil, Audioformat, Datenrate, Absender,
  Aufnahme, fehlerhafte Frames) und einmal pro halbe Minute aus ffprobe auf dem letzten Segment (Bildrate).
- Vorschau und Pegel: Pro Spur liest ein FFmpeg-Prozess den Eingang lokal per RTMP von MediaMTX mit.
  Er dekodiert das Video (auf dem Mac per VideoToolbox), schreibt PREVIEW_FPS kleine JPEGs pro Sekunde und
  das Audio als 16-kHz-PCM. Das Dashboard bekommt die Bilder als MJPEG-Strom (`/api/inputs/<spur>/live.mjpg`).
  Das kostet etwa 10 % eines Kerns je Spur und läuft nur, solange jemand die Live-Ansicht offen hat.
- Beim Streamende trennt `kick_publishers` die ISO-Eingänge, damit die Aufnahme sauber abschließt.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import math
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import numpy as np

from . import media
from .config import Settings

log = logging.getLogger(__name__)
RATE = 16000
BLOCK = RATE // 10            # 100 ms je Messwert
FLOOR_DB = -60.0
HOLD_S = 1.5
PREVIEW_FPS = 10


def dbfs(x: float) -> float:
    return max(FLOOR_DB, 20 * math.log10(x)) if x > 0 else FLOOR_DB


@dataclass
class Levels:
    rms: list[float] = field(default_factory=lambda: [FLOOR_DB, FLOOR_DB])
    peak: list[float] = field(default_factory=lambda: [FLOOR_DB, FLOOR_DB])
    hold: list[float] = field(default_factory=lambda: [FLOOR_DB, FLOOR_DB])
    hold_t: list[float] = field(default_factory=lambda: [0.0, 0.0])
    clip_t: float = 0.0       # letzter Zeitpunkt mit Übersteuerung
    t: float = 0.0

    def update(self, block: np.ndarray, now: float) -> None:
        """block: int16, Form (n, 2)."""
        x = block.astype(np.float32) / 32768.0
        for ch in range(min(2, x.shape[1])):
            c = x[:, ch]
            r = dbfs(float(np.sqrt(np.mean(c * c))))
            pk = float(np.max(np.abs(c))) if len(c) else 0.0
            p = dbfs(pk)
            self.rms[ch], self.peak[ch] = round(r, 1), round(p, 1)
            if p >= self.hold[ch] or now - self.hold_t[ch] > HOLD_S:
                self.hold[ch], self.hold_t[ch] = round(p, 1), now
            if pk >= 0.989:   # ≈ −0,1 dBFS
                self.clip_t = now
        self.t = now

    def as_dict(self, now: float) -> dict:
        return {"rms": self.rms, "peak": self.peak, "hold": self.hold, "clip": now - self.clip_t < 2.0,
                "age": round(now - self.t, 1) if self.t else None}


class Preview:
    """Ein FFmpeg-Prozess pro Spur: Keyframe-JPEG in eine Datei, Audio als PCM auf stdout."""

    def __init__(self, role: str, path: str, url: str, jpg: Path, audio_only: bool = False):
        self.role, self.path, self.url, self.jpg = role, path, url, jpg
        self.audio_only = audio_only   # Audio-ISO: nur Pegel, kein Vorschaubild (OBS schickt nur ein Mini-Bild)
        self.levels = Levels()
        self.proc: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task | None = None
        self.error = ""
        self.stderr: collections.deque[str] = collections.deque(maxlen=20)

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def start(self) -> None:
        if not self.running:
            self.task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
        if self.proc and self.proc.returncode is None:
            self.proc.kill()
        self.proc = None
        self.levels = Levels()

    def command(self) -> list[str]:
        # -y/-nostdin: das Vorschaubild existiert nach einem Neustart schon – ohne -y fragt FFmpeg nach und bricht ab.
        # out_range=full: Der MJPEG-Encoder von FFmpeg ≥ 9 lehnt TV-Range-YUV ab (so liefert z. B. VideoToolbox
        # auf dem Mac); ohne Umrechnung stirbt der Prozess sofort und die Vorschau friert ein.
        # Enhanced RTMP: Ohne angekündigte Codecs liefert MediaMTX einem RTMP-Leser nur H.264 – bei H.265/AV1
        # aus OBS („skipping track 1 (H265)“) käme nur der Ton an und das Vorschaubild bliebe stehen.
        rtmp = ["-rtmp_enhanced_codecs", "hvc1,avc1,av01,vp09"] if self.url.startswith("rtmp") else []
        # Alle Frames dekodieren (nicht nur Keyframes), sonst ruckelt die Vorschau mit 1 Bild/s.
        # VideoToolbox hält das bei drei 1440p-Spuren bei rund 10 % CPU je Spur.
        hw = ["-hwaccel", "videotoolbox"] if sys.platform == "darwin" else []
        video = [] if self.audio_only else [
            "-map", "0:v:0?", "-vf", f"fps={PREVIEW_FPS},scale=640:-2:out_range=full", "-q:v", "6",
            "-f", "image2", "-update", "1", "-atomic_writing", "1", str(self.jpg)]
        return [media.FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-fflags", "nobuffer",
                *rtmp, *([] if self.audio_only else hw), "-i", self.url, *video,
                "-map", "0:a:0?", "-ac", "2", "-ar", str(RATE), "-f", "s16le", "pipe:1"]

    async def _drain(self, proc: asyncio.subprocess.Process) -> None:
        while line := await proc.stderr.readline():
            self.stderr.append(line.decode(errors="ignore").strip())

    async def frames(self, poll: float = 0.03):
        """Jedes neue Vorschaubild genau einmal (für den MJPEG-Strom ans Dashboard)."""
        last = 0
        while True:
            try:
                m = self.jpg.stat().st_mtime_ns
                if m != last:
                    data = self.jpg.read_bytes()
                    last = m
                    if data[:2] == b"\xff\xd8":
                        yield data
            except OSError:
                pass
            await asyncio.sleep(poll)

    async def _run(self) -> None:
        backoff = 2.0
        while True:
            self.jpg.parent.mkdir(parents=True, exist_ok=True)
            self.stderr.clear()
            try:
                self.proc = await asyncio.create_subprocess_exec(*self.command(), stdout=asyncio.subprocess.PIPE,
                                                                 stderr=asyncio.subprocess.PIPE)
                # stderr laufend leeren: Decoder-Meldungen (z. B. beim Einstieg mitten in einer GOP) füllen sonst
                # den Pipe-Puffer, und FFmpeg bleibt hängen – die Vorschau friert ein.
                drain = asyncio.create_task(self._drain(self.proc))
                need = BLOCK * 4  # 2 Kanäle × 2 Byte
                while True:
                    data = await self.proc.stdout.readexactly(need)
                    self.levels.update(np.frombuffer(data, dtype=np.int16).reshape(-1, 2), time.time())
                    backoff = 2.0
            except asyncio.IncompleteReadError:
                if self.proc:
                    await self.proc.wait()
                    await drain
                self.error = self.stderr[-1][:200] if self.stderr else "Eingang getrennt"
            except asyncio.CancelledError:
                if self.proc and self.proc.returncode is None:
                    self.proc.kill()
                raise
            except Exception as e:  # noqa: BLE001
                self.error = str(e)[:200]
            finally:
                if self.proc and self.proc.returncode is None:
                    self.proc.kill()
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2)


class InputMonitor:
    def __init__(self, cfg: Settings, director=None):
        self.cfg = cfg
        self.director = director
        self.api = cfg.mediamtx.api.rstrip("/")
        self.paths = cfg.tracks.all()                      # Rolle → MediaMTX-Pfad
        self.state: dict[str, dict] = {}
        self._bytes: dict[str, tuple[float, int]] = {}
        self._probe: dict[str, tuple[float, dict]] = {}
        self.previews: dict[str, Preview] = {}
        self.watch_until = 0.0
        self.paused_until = 0.0                            # nach Streamende keine Vorschau neu starten
        prev_dir = cfg.paths.path("work") / "preview"
        host = "127.0.0.1"
        port = cfg.mediamtx.rtmp_port
        self.info = {t["role"]: t for t in cfg.tracks.info()}
        for role, path in self.paths.items():
            self.previews[role] = Preview(role, path, f"rtmp://{host}:{port}/{path}", prev_dir / f"{role}.jpg",
                                          audio_only=cfg.tracks.audio_only(role))

    # ------------------------------------------------------------------ Zuschauer
    def watch(self, seconds: float = 25.0) -> None:
        """Dashboard meldet: Live-Ansicht ist offen. Vorschau läuft, solange regelmäßig gemeldet wird."""
        self.watch_until = time.time() + seconds

    @property
    def watched(self) -> bool:
        return time.time() < self.watch_until

    # ------------------------------------------------------------------ MediaMTX
    async def _get(self, c: httpx.AsyncClient, *paths: str) -> list[dict]:
        for p in paths:  # neue API-Pfade zuerst, ältere MediaMTX-Versionen als Rückfall
            try:
                r = await c.get(self.api + p)
                if r.status_code == 200:
                    return r.json().get("items", [])
            except (httpx.HTTPError, ValueError):
                return []
        return []

    async def poll(self) -> None:
        now = time.time()
        async with httpx.AsyncClient(timeout=2) as c:
            items = await self._get(c, "/v3/paths/list")
            conns = await self._get(c, "/v3/rtmp/conns/list", "/v3/rtmpconns/list")
            conns += await self._get(c, "/v3/srt/conns/list", "/v3/srtconns/list")
        by_path = {i.get("name"): i for i in items}
        sender = {cn.get("path"): cn for cn in conns if cn.get("state") in ("publish", None)}
        offsets = {}
        sid = self.director.sid() if self.director else None
        if sid:
            offsets = self.director.db.offsets(sid)
        for role, path in self.paths.items():
            it = by_path.get(path) or {}
            ready = bool(it.get("ready") or it.get("online"))
            inbound = int(it.get("inboundBytes", it.get("bytesReceived", 0)) or 0)
            prev = self._bytes.get(path)
            kbps = None
            if prev and inbound >= prev[1] and now > prev[0]:
                kbps = round((inbound - prev[1]) * 8 / (now - prev[0]) / 1000)
            self._bytes[path] = (now, inbound)
            video, audio = {}, {}
            for tr in it.get("tracks2") or []:
                codec, props = tr.get("codec", ""), tr.get("codecProps") or {}
                if "width" in props or codec in ("H264", "H265", "AV1", "VP9"):
                    video = {"codec": codec, "width": props.get("width"), "height": props.get("height"),
                             "profile": props.get("profile"), "level": props.get("level")}
                else:
                    audio = {"codec": codec, "sample_rate": props.get("sampleRate"), "channels": props.get("channelCount")}
            if not it.get("tracks2"):
                names = [t if isinstance(t, str) else t.get("codec", "") for t in it.get("tracks") or []]
                if names:
                    video = {"codec": names[0]}
                    audio = {"codec": names[1]} if len(names) > 1 else {}
            if ready and video:
                video["fps"] = await self._fps(role, path)
            seg_age = self._segment_age(path)
            cn = sender.get(path) or {}
            src = it.get("source") or {}
            pv = self.previews[role]
            self.state[role] = {
                "role": role, "path": path, "ready": ready,
                "since": it.get("readyTime") or it.get("onlineTime"),
                "kbps": kbps if ready else 0, "bytes": inbound,
                "video": video, "audio": audio,
                "sender": (cn.get("remoteAddr") or "").rsplit(":", 1)[0] or None,
                "protocol": {"rtmpConn": "RTMP", "srtConn": "SRT", "rtmpsConn": "RTMPS"}.get(src.get("type"), src.get("type")),
                "recording": bool(it.get("recording")) if "recording" in it else (seg_age is not None and seg_age < 15),
                "segment_age": seg_age,
                "frames_error": it.get("inboundFramesInError", 0),
                "readers": it.get("readerCount", len(it.get("readers") or [])),
                "offset_ms": round(offsets[role] * 1000) if role in offsets else None,
                "preview": pv.running,
                "preview_error": pv.error if not ready or not pv.running else "",
            }

    def _segment_age(self, path: str) -> float | None:
        folder = self.cfg.paths.path("recordings") / path
        try:
            newest = max((f.stat().st_mtime for f in folder.glob("*.mp4")), default=None)
        except OSError:
            return None
        return round(time.time() - newest, 1) if newest else None

    async def _fps(self, role: str, path: str) -> float | None:
        cached = self._probe.get(role)
        if cached and time.time() - cached[0] < 30:
            return cached[1].get("fps")
        folder = self.cfg.paths.path("recordings") / path
        files = sorted(folder.glob("*.mp4"))
        info: dict = {}
        if len(files) >= 2:
            try:
                pr = await asyncio.to_thread(media.probe, files[-2])
                v = next((s for s in pr.get("streams", []) if s.get("codec_type") == "video"), {})
                num, _, den = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1").partition("/")
                info["fps"] = round(float(num) / float(den or 1), 2) if float(den or 1) else None
            except (media.MediaError, ValueError, ZeroDivisionError):
                pass
        self._probe[role] = (time.time(), info)
        return info.get("fps")

    # ------------------------------------------------------------------ Steuerung
    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.poll()
            except Exception as e:  # noqa: BLE001
                log.debug("Eingänge: %s", e)
            want = self.watched and time.time() > self.paused_until
            for role, pv in self.previews.items():
                ready = self.state.get(role, {}).get("ready")
                if want and ready and not pv.running:
                    pv.error = ""
                    pv.start()
                elif pv.running and (not want or not ready):
                    await pv.stop()
            await asyncio.sleep(1.0)

    async def level_loop(self, emit, stop: asyncio.Event) -> None:
        """Pegel und Vorschau-Zeitstempel 10× pro Sekunde ans Dashboard (nur solange Vorschau läuft)."""
        while not stop.is_set():
            if any(p.running for p in self.previews.values()):
                now = time.time()
                data = {}
                for role, p in self.previews.items():
                    if p.running:
                        try:
                            mtime = p.jpg.stat().st_mtime
                        except OSError:
                            mtime = 0
                        data[role] = {**p.levels.as_dict(now), "frame": mtime}
                await emit("levels", levels=data)
                await asyncio.sleep(0.1)
            else:
                await asyncio.sleep(0.5)

    async def stop_previews(self, pause_s: float = 30.0) -> None:
        self.paused_until = time.time() + pause_s
        for p in self.previews.values():
            await p.stop()

    async def kick_publishers(self) -> list[str]:
        """Trennt alle Absender auf den ISO-Pfaden (RTMP/SRT). Gibt die getrennten Pfade zurück."""
        kicked = []
        async with httpx.AsyncClient(timeout=3) as c:
            items = await self._get(c, "/v3/paths/list")
            for it in items:
                if it.get("name") not in self.paths.values():
                    continue
                src = it.get("source") or {}
                kind, sid_ = src.get("type"), src.get("id")
                if not sid_:
                    continue
                routes = {"rtmpConn": ("/v3/rtmp/conns/kick/", "/v3/rtmpconns/kick/"),
                          "rtmpsConn": ("/v3/rtmps/conns/kick/", "/v3/rtmpsconns/kick/"),
                          "srtConn": ("/v3/srt/conns/kick/", "/v3/srtconns/kick/")}.get(kind)
                if not routes:
                    continue
                for route in routes:
                    try:
                        r = await c.post(self.api + route + sid_)
                    except httpx.HTTPError:
                        break
                    if r.status_code == 200:
                        kicked.append(it["name"])
                        break
        return kicked

    def snapshot(self) -> list[dict]:
        out = []
        for role, path in self.paths.items():
            meta = self.info.get(role, {})
            out.append({**(self.state.get(role) or {"role": role, "path": path, "ready": False}),
                        "name": meta.get("name", role), "audio_only": bool(meta.get("audio_only")),
                        "core": bool(meta.get("core", True))})
        return out
