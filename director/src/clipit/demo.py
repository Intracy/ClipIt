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


# Schemenhaftes Demo-Material: ein Avatar-Icon als „Facecam“ und ein einfaches Jump-and-Run als „Game“.
AVATAR_ALPHA = ("if(lte(hypot(X-640,Y-300),118),255,"
                "if(lte(pow((X-640)/285,2)+pow((Y-760)/270,2),1),255,0))")
LEVEL = ",".join([
    "drawbox=y=0:w=iw:h=180:c=0x2c3a58:t=fill",
    *[f"drawbox=x={x}:y={y}:w={w}:h={540 - y}:c=0x2e4a3f:t=fill" for x, y, w in ((200, 330, 520), (1500, 300, 700), (2900, 320, 600))],
    "drawbox=x=0:y=440:w=iw:h=100:c=0x4a3b2e:t=fill", "drawbox=x=0:y=440:w=iw:h=14:c=0x5f8a4a:t=fill",
    *[f"drawbox=x={x}:y=440:w={w}:h=100:c=0x1a1424:t=fill" for x, w in ((1000, 160), (2500, 200))],
    *[f"drawbox=x={x}:y={y}:w={w}:h=28:c=0x8a6a3e:t=fill" for x, y, w in ((600, 300, 180), (1300, 260, 220), (2100, 290, 160), (3200, 250, 200))],
    *[f"drawbox=x={x}:y={y}:w=70:h={440 - y}:c=0x3f7a4a:t=fill,drawbox=x={x - 10}:y={y - 10}:w=90:h=24:c=0x4a8a55:t=fill"
      for x, y in ((1800, 360), (3000, 340))],
    *[f"drawbox=x={x}:y={y}:w=22:h=22:c=0xd8b04a:t=fill" for x, y in ((660, 250), (720, 250), (1380, 210), (1440, 210), (3260, 200))],
    *[f"drawbox=x={x}:y=404:w=44:h=36:c=0x8a4a5a:t=fill" for x in (900, 2350)],
])
JUMP = "abs(sin(t*2.2))*150"
HERO = (f"drawbox=x=300:y='396-{JUMP}':w=40:h=44:c=0xc96a6a:t=fill,"
        f"drawbox=x=306:y='376-{JUMP}':w=28:h=24:c=0xe0b49a:t=fill,"
        f"drawbox=x=302:y='372-{JUMP}':w=36:h=8:c=0xc04a4a:t=fill")
SIZES = {"facecam": "1280:720", "game": "1920:1080", "guests": "320:180"}


def _assets(folder: Path) -> tuple[Path, Path]:
    avatar, level = folder / "avatar.png", folder / "level.png"
    media.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
               f"color=c=0x8a7fb0:s=1280x720,format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='{AVATAR_ALPHA}'",
               "-frames:v", "1", str(avatar)])
    media.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x24304a:s=3840x540",
               "-vf", LEVEL, "-frames:v", "1", str(level)])
    return avatar, level


def _video_args(track: str, avatar: Path, level: Path) -> list[str]:
    if track == "facecam":
        return ["-f", "lavfi", "-i", "gradients=s=1280x720:r=30:c0=0x241f33:c1=0x13101c:c2=0x3d1a78:n=3:speed=0.01",
                "-loop", "1", "-i", str(avatar), "-filter_complex",
                "[1]format=rgba,colorchannelmixer=aa=0.85[a];[0][a]overlay=x='6*sin(t*0.9)':y='8*sin(t*1.7)',gblur=sigma=2[v]"]
    if track == "game":
        return ["-loop", "1", "-i", str(level), "-filter_complex",
                f"[0]crop=960:540:x='mod(t*140\\,2880)':y=0,{HERO},gblur=sigma=1.2,eq=saturation=0.8,scale=1920:1080[v]"]
    return ["-f", "lavfi", "-i", "color=c=0x13101c:s=320x180:r=10", "-filter_complex", "[0]null[v]"]


def _segments(root: Path, track: str, t0: float, n: int, hz: int, seg: float = 10.0) -> None:
    """Rendert eine durchgehende Quelle und zerlegt sie in MediaMTX-artige 10-s-Segmente."""
    folder = root / track
    folder.mkdir(parents=True, exist_ok=True)
    avatar, level = _assets(root)
    full = folder / "_full.mp4"
    total = n * seg
    args = _video_args(track, avatar, level)
    audio_idx = 2 if track == "facecam" else 1
    subprocess.run([media.FFMPEG, "-v", "error", "-y", *args[:-2], "-f", "lavfi", "-i", f"sine=f={hz}:r=48000",
                    args[-2], args[-1] + f";[{audio_idx}]volume=0.3[a]", "-map", "[v]", "-map", "[a]",
                    "-t", f"{total}", "-r", "30", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac",
                    str(full)], check=True)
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
