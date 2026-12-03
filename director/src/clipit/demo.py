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


def _segments(root: Path, track: str, t0: float, n: int, size: str, hz: int, seg: float = 10.0) -> None:
    folder = root / track
    folder.mkdir(parents=True, exist_ok=True)
    src = "testsrc2" if track == "game" else "smptehdbars" if track == "facecam" else "color=c=0x13101c"
    for i in range(n):
        start = t0 + i * seg
        name = dt.datetime.fromtimestamp(start).strftime("%Y-%m-%d_%H-%M-%S-%f") + ".mp4"
        subprocess.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}{':' if '=' in src else '='}s={size}:r=30:d={seg}", "-f", "lavfi", "-i", f"sine=f={hz}:r=48000:d={seg}",
                        "-af", "volume=0.3", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac",
                        "-shortest", str(folder / name)], check=True)


def build(cfg: Settings, minutes: float = 2.0) -> None:
    root = cfg.paths.path("recordings")
    t0 = time.time() - minutes * 60 - 120
    n = int(minutes * 6)
    _segments(root, "facecam", t0, n, "1280x720", 330)
    _segments(root, "game", t0, n, "1920x1080", 220)
    _segments(root, "guests", t0, n, "320x180", 550)
    d = Director(cfg)
    d.scan_once(stale=0)
    sid = d.db.streams()[0]["id"]
    d.db.set_stream_game(sid, "Super Mario 64", "default")
    d.db.end_stream(sid, t0 + n * 10)
    words, t = [], t0 + 5
    for speaker, line in LINES:
        for w in line.split():
            words.append(Word(t0=t, t1=t + 0.32, text=w, speaker=speaker, track="facecam" if speaker == "Tobias" else "guests"))
            t += 0.4
        t += 2.5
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
