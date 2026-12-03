"""Gemeinsame Test-Hilfen: synthetische MediaMTX-Segmente mit FFmpeg-Testquellen."""
from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

import pytest

from clipit.config import Settings
from clipit.db import DB


def seg_name(t: float) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d_%H-%M-%S-%f") + ".mp4"


def make_segments(root: Path, track: str, t0: float, count: int, size: str, seg_s: float = 10.0,
                  audio_hz: int = 440, beep_at: float | None = None) -> list[Path]:
    """Erzeugt `count` Segmente à `seg_s` Sekunden. Optional ein 1-kHz-Piepton ab `beep_at` (Sekunden ab t0)."""
    folder = root / track
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(count):
        start = t0 + i * seg_s
        p = folder / seg_name(start)
        a = f"sine=f={audio_hz}:r=48000:d={seg_s}"
        if beep_at is not None and i * seg_s <= beep_at < (i + 1) * seg_s:
            local = beep_at - i * seg_s
            a = (f"sine=f={audio_hz}:r=48000:d={seg_s},volume=0.05[base];sine=f=1000:r=48000:d=0.1,adelay={int(local * 1000)}"
                 f",apad=whole_dur={seg_s}[b];[base][b]amix=inputs=2:normalize=0")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={seg_s}",
                        "-f", "lavfi", "-i", f"sine=f=1:r=48000:d={seg_s}", "-filter_complex", f"{a}[aout]",
                        "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30",
                        "-c:a", "aac", "-t", str(seg_s), str(p)], check=True)
        out.append(p)
    return out


@pytest.fixture
def cfg(tmp_path: Path) -> Settings:
    s = Settings()
    s.paths.recordings = str(tmp_path / "rec")
    s.paths.work = str(tmp_path / "work")
    s.paths.clips = str(tmp_path / "clips")
    s.paths.ready = str(tmp_path / "ready")
    s.paths.archive = str(tmp_path / "nas")
    s.paths.db = str(tmp_path / "clipit.db")
    s.transcribe.backend = "none"
    s.claude.vision_qa = False
    s.render.video_codec = "libx264"
    s.render.fps = 30
    s.server.pin = ""
    s.ensure_dirs()
    return s


@pytest.fixture
def db(cfg: Settings) -> DB:
    return DB(cfg.paths.path("db"))
