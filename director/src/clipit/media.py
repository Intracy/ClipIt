"""Kleine FFmpeg/ffprobe-Helfer."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np

# Homebrew-ffmpeg ist seit 8.x abgespeckt (ohne libass → keine eingebrannten Untertitel). Das vollständige
# ffmpeg-full ist keg-only und liegt nicht im PATH, daher wird es hier zuerst gesucht.
_FULL_BIN = Path("/opt/homebrew/opt/ffmpeg-full/bin")


def _find(tool: str) -> str:
    full = _FULL_BIN / tool
    return str(full) if full.exists() else (shutil.which(tool) or tool)


FFMPEG = _find("ffmpeg")
FFPROBE = _find("ffprobe")


class MediaError(RuntimeError):
    pass


def run(cmd: list[str], timeout: float | None = None, cwd: str | Path | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if proc.returncode != 0:
        raise MediaError(f"{Path(cmd[0]).name} fehlgeschlagen ({proc.returncode}): {proc.stderr[-1500:]}")
    return proc


def probe(path: str | Path) -> dict:
    out = run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]).stdout
    return json.loads(out)


def duration(path: str | Path) -> float:
    try:
        return float(probe(path)["format"]["duration"])
    except (KeyError, ValueError, MediaError):
        return 0.0


def has_audio(path: str | Path) -> bool:
    try:
        return any(s.get("codec_type") == "audio" for s in probe(path)["streams"])
    except MediaError:
        return False


def video_size(path: str | Path) -> tuple[int, int]:
    for s in probe(path)["streams"]:
        if s.get("codec_type") == "video":
            return int(s["width"]), int(s["height"])
    raise MediaError(f"Keine Videospur in {path}")


def write_concat_list(paths: list[str | Path], out: Path) -> Path:
    lines = []
    for p in paths:
        escaped = str(Path(p).resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def read_pcm(path: str | Path, rate: int = 16000, start: float | None = None, dur: float | None = None) -> np.ndarray:
    """Mono-Float32-Audio aus einer Datei oder Concat-Liste."""
    cmd = [FFMPEG, "-v", "error"]
    if str(path).endswith(".txt"):
        cmd += ["-f", "concat", "-safe", "0"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if dur is not None:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"]
    proc = subprocess.run(cmd, capture_output=True, timeout=600)
    if proc.returncode != 0:
        raise MediaError(proc.stderr.decode(errors="replace")[-800:])
    return np.frombuffer(proc.stdout, dtype=np.float32)


def write_wav(path: str | Path, src: str | Path, start: float | None = None, dur: float | None = None, rate: int = 16000) -> Path:
    cmd = [FFMPEG, "-v", "error", "-y"]
    if str(src).endswith(".txt"):
        cmd += ["-f", "concat", "-safe", "0"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src)]
    if dur is not None:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(rate), str(path)]
    run(cmd, timeout=600)
    return Path(path)


def has_encoder(name: str) -> bool:
    try:
        out = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return f" {name} " in out


def has_filter(name: str) -> bool:
    try:
        out = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return f" {name} " in out
