"""Sprachbefehl „Clip das“ im Live-Transkript deines Mics."""
from __future__ import annotations

import re
import unicodedata

from ..models import Word


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


class VoiceTrigger:
    def __init__(self, phrases: list[str], cooldown_s: float = 20.0, speaker: str = "Tobias"):
        self.phrases = [_norm(p).split() for p in phrases if p.strip()]
        self.cooldown_s = cooldown_s
        self.speaker = speaker
        self.last_hit = -1e18

    def check(self, words: list[Word]) -> list[float]:
        """Gibt die Zeitpunkte (Ende der Phrase) erkannter Befehle zurück."""
        own = [w for w in words if w.speaker == self.speaker]
        tokens: list[tuple[str, float]] = []
        for w in own:
            for tok in _norm(w.text).split():
                tokens.append((tok, w.t1))
        hits: list[float] = []
        for i in range(len(tokens)):
            for phrase in self.phrases:
                seq = [t for t, _ in tokens[i:i + len(phrase)]]
                if seq == phrase:
                    t = tokens[i + len(phrase) - 1][1]
                    if t - self.last_hit >= self.cooldown_s:
                        hits.append(t)
                        self.last_hit = t
        return hits
