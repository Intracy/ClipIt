"""Lautstärke-Spitzen (Lachen, Schreien, Explosionen) als Signal für die Auswahl."""
from __future__ import annotations

import numpy as np

from ..models import Signal


def loudness_db(samples: np.ndarray, rate: int = 16000, window_s: float = 0.5) -> np.ndarray:
    n = int(rate * window_s)
    if len(samples) < n:
        return np.array([])
    frames = len(samples) // n
    x = samples[: frames * n].reshape(frames, n)
    rms = np.sqrt((x.astype(np.float64) ** 2).mean(axis=1)) + 1e-9
    return 20 * np.log10(rms)


def peaks(samples: np.ndarray, t0: float, kind: str, baseline_db: float | None = None, rate: int = 16000,
          window_s: float = 0.5, jump_db: float = 12.0, floor_db: float = -30.0) -> tuple[list[Signal], float]:
    """Findet Fenster, die deutlich über dem gleitenden Grundpegel liegen.

    Gibt Signale und den neuen Grundpegel zurück (für den nächsten Block).
    """
    db = loudness_db(samples, rate, window_s)
    if db.size == 0:
        return [], baseline_db if baseline_db is not None else -50.0
    base = baseline_db if baseline_db is not None else float(np.median(db))
    out: list[Signal] = []
    for i, v in enumerate(db):
        if v > floor_db and v - base >= jump_db:
            out.append(Signal(t=t0 + i * window_s, kind=kind, value=round(float(v - base), 1)))
        base = 0.98 * base + 0.02 * float(v)   # langsamer Grundpegel
    # dicht beieinander liegende Spitzen zusammenfassen
    merged: list[Signal] = []
    for s in out:
        if merged and s.t - merged[-1].t <= 1.5:
            merged[-1].value = max(merged[-1].value, s.value)
        else:
            merged.append(s)
    return merged, base
