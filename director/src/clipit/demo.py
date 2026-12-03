"""Demo ohne Stream: synthetische Spuren, Transkript und ein paar Clips – zum Ausprobieren des Dashboards."""
from __future__ import annotations

import asyncio
import datetime as dt
import subprocess
import time
from pathlib import Path

from . import media
from .config import Settings
from .models import Candidate, Layout, Signal, Source, Status, Word
from .worker import Director

LINES = [
    ("Tobias", "okay Chat jetzt kommt der Sprung den ich seit drei Stunden nicht schaffe"),
    ("Tobias", "nein nein nein nein das kann doch nicht wahr sein"),
    ("Gäste", "Alter du bist einfach rückwärts reingelaufen"),
    ("Tobias", "ich schwöre das war Absicht das war Taktik"),
    ("Tobias", "clip das bitte sofort"),
    ("Gäste", "der Boss hat dich mit einem Schlag weggehauen"),
    ("Tobias", "wartet wartet ich hab noch ein Leben übrig"),
    ("Tobias", "und JA geschafft endlich der Stern gehört mir"),
]


SOURCES = {
    # Synthetisches Material im ClipIt-Look: violette Verläufe als „Facecam“, Fraktal-Zoom als „Game“
    "facecam": "gradients=s=1280x720:r=30:c0=0x3d1a78:c1=0x07060b:c2=0x0f3a40:n=3:speed=0.02",
    "game": "mandelbrot=s=960x540:r=30:start_scale=3:end_scale=0.0005:end_pts=3600",
    "guests": "color=c=0x13101c:s=320x180:r=10",
}
SIZES = {"facecam": "1280:720", "game": "1920:1080", "guests": "320:180"}


def _segments(root: Path, track: str, t0: float, n: int, hz: int, seg: float = 10.0) -> None:
    """Rendert eine durchgehende Quelle und zerlegt sie in MediaMTX-artige 10-s-Segmente."""
    folder = root / track
    folder.mkdir(parents=True, exist_ok=True)
    full = folder / "_full.mp4"
    total = n * seg
    subprocess.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", SOURCES[track], "-f", "lavfi",
                    "-i", f"sine=f={hz}:r=48000", "-t", f"{total}", "-vf", f"scale={SIZES[track]}", "-af", "volume=0.3",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac", str(full)], check=True)
    for i in range(n):
        name = dt.datetime.fromtimestamp(t0 + i * seg).strftime("%Y-%m-%d_%H-%M-%S-%f") + ".mp4"
        subprocess.run([media.FFMPEG, "-v", "error", "-y", "-ss", f"{i * seg}", "-i", str(full), "-t", f"{seg}",
                        "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac", str(folder / name)], check=True)
    full.unlink()


def build(cfg: Settings, minutes: float = 2.0) -> None:
    root = cfg.paths.path("recordings")
    t0 = time.time() - minutes * 60 - 120
    n = int(minutes * 6)
    _segments(root, "facecam", t0, n, 330)
    _segments(root, "game", t0, n, 220)
    _segments(root, "guests", t0, n, 550)
    d = Director(cfg)
    d.scan_once(stale=0)
    sid = d.db.streams()[0]["id"]
    d.db.set_stream_game(sid, "Super Mario 64", "default")
    d.db.end_stream(sid, t0 + n * 10)
    words = []
    for i, (speaker, line) in enumerate(LINES):
        t = t0 + 5 + i * 10  # eine Zeile alle 10 s, damit jeder Demo-Clip Untertitel hat
        for w in line.split():
            words.append(Word(t0=t, t1=t + 0.32, text=w, speaker=speaker, track="facecam" if speaker == "Tobias" else "guests"))
            t += 0.4
    d.db.add_words(sid, words, "final")
    d.db.add_signals(sid, [Signal(t=t0 + 30, kind="loud_mic", value=14), Signal(t=t0 + 40, kind="deck", note="Stream Deck"),
                           Signal(t=t0 + 60, kind="chat_rate", value=48)])

    clips = [
        Candidate(start=t0 + 5, end=t0 + 32, hook_start=t0 + 14, hook_end=t0 + 16.5, cold_open=True, layout=Layout.split,
                  title="Der Sprung, der nie klappt", hook_text="3 Stunden für DAS?", score=86,
                  reason="Aufbau, Scheitern und Ausrede in 30 Sekunden; Gast liefert die Pointe.", source=Source.auto),
        Candidate(start=t0 + 28, end=t0 + 52, layout=Layout.facecam, title="„Das war Taktik“", hook_text="Er meint das ernst",
                  score=72, reason="Reaktion ohne Spielbild verständlich.", source=Source.deck),
        Candidate(start=t0 + 55, end=t0 + 80, layout=Layout.split, title="Ein Leben übrig", hook_text="Letzte Chance",
                  score=64, reason="Spannung bis zum Stern.", source=Source.voice),
    ]

    async def run() -> None:
        for c in clips:
            r = await d.create_clip(sid, c)
            await d.render_clip(d.db.clip(r.id))
        rs = d.db.clips(stream_id=sid)
        if rs:
            await d.approve(rs[-1].id)

    asyncio.run(run())
    print(f"Demo bereit: {len(d.db.clips(status=[Status.ready]))} Clips im Review")
