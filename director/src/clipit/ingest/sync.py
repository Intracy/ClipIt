"""Spur-Synchronisation über ein Startsignal (Blitz + 1-kHz-Piepton).

OBS spielt beim Streamstart die Medienquelle „ClipIt Sync“ in allen ISO-Szenen ab.
Wir suchen den Piepton in jeder Spur; der Unterschied der Fundstellen ist der Versatz.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import media

TONE_HZ = 1000.0


def tone_onset(samples: np.ndarray, rate: int = 16000, hz: float = TONE_HZ, frame_ms: float = 5.0) -> float | None:
    """Zeit (s) des ersten deutlichen Tons bei `hz` (Goertzel je Fenster)."""
    n = int(rate * frame_ms / 1000)
    if len(samples) < n * 4:
        return None
    frames = len(samples) // n
    x = samples[: frames * n].reshape(frames, n)
    k = int(0.5 + n * hz / rate)
    w = 2 * np.pi * k / n
    coeff = 2 * np.cos(w)
    s1 = np.zeros(frames)
    s2 = np.zeros(frames)
    for i in range(n):
        s0 = x[:, i] + coeff * s1 - s2
        s2, s1 = s1, s0
    power = s1 ** 2 + s2 ** 2 - coeff * s1 * s2
    total = (x ** 2).sum(axis=1) * n / 2 + 1e-12
    ratio = power / total           # Anteil der Energie im Zielton
    loud = power > (power.max() * 0.25)
    hits = np.where((ratio > 0.5) & loud)[0]
    return float(hits[0] * n / rate) if len(hits) else None


def measure_offsets(sources: dict[str, Path], seconds: float = 30.0, reference: str = "facecam") -> dict[str, float]:
    """Versatz jeder Spur gegenüber der Referenzspur in Sekunden.

    sources: Spurname -> Datei oder Concat-Liste mit dem Streambeginn (Startzeit = Dateistart).
    Ergebnis positiv = das Signal kommt in dieser Spur später an.
    """
    onsets: dict[str, float] = {}
    for track, path in sources.items():
        try:
            pcm = media.read_pcm(path, dur=seconds)
        except media.MediaError:
            continue
        on = tone_onset(pcm)
        if on is not None:
            onsets[track] = on
    if reference not in onsets:
        return {}
    ref = onsets[reference]
    return {t: round(o - ref, 3) for t, o in onsets.items()}


def make_sync_clip(out: Path, width: int = 1920, height: int = 1080, fps: int = 60) -> Path:
    """Erzeugt die Sync-Medienquelle für OBS: 3 s Schwarz, bei 1,0 s ein weißer Blitz mit 100-ms-Piepton."""
    flash = "between(t,1.0,1.1)"
    media.run([
        media.FFMPEG, "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d=3",
        "-f", "lavfi", "-i", f"sine=frequency={int(TONE_HZ)}:sample_rate=48000:duration=3",
        "-filter_complex",
        f"[0:v]drawbox=x=0:y=0:w=iw:h=ih:color=white@1:t=fill:enable='{flash}'[v];"
        f"[1:a]volume=enable='not({flash})':volume=0,volume=0.8[a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out),
    ])
    return out
