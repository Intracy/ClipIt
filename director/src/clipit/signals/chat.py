"""Chat-Reaktionen: Emotes und Wörter nach Stimmung einordnen und Chat-Ausbrüche erkennen.

Der Chat reagiert verzögert: Stream-Latenz (2–6 s) plus Reaktionszeit der Zuschauer. Ein Ausbruch
um 21:14:30 meint also meist etwas, das um 21:14:20 passiert ist. `delay_s` verschiebt den Anker
entsprechend; den genauen Anfang der Situation sucht danach Claude im Transkript.

Erkannt werden Twitch-Emotes (EventSub liefert sie als eigene Fragmente) und Emotes von 7TV, BTTV
und FFZ, die im Chat als normale Wörter ankommen, dazu Wörter wie „haha“, „xD“ oder „OMG“.
"""
from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass, field

from ..config import ChatCfg
from ..models import Signal

# Stimmung → Gewicht für den Reaktions-Score. Lachen und Wow sind die stärksten Clip-Kandidaten.
WEIGHTS = {"laugh": 1.0, "hype": 1.0, "tension": 0.7, "fail": 0.8}
LABELS = {"laugh": "lacht", "hype": "Wow/Hype", "tension": "Spannung", "fail": "Fail"}
PATTERNS = {
    "laugh": re.compile(r"^(?:a?ha(?:ha)+h?|he(?:he)+|hihi+|x+d+|lol+|lmao+|rofl|kek+)$", re.I),
    "hype": re.compile(r"^(?:w+o+w+|omg+|pog+|wtf+|krass+|alter+|wahnsinn|geil+|holy)$", re.I),
}


def _norm(token: str) -> str:
    return token.strip(".,!?:;\"'()[]")


@dataclass
class Bucket:
    t: float
    messages: int = 0
    chatters: set = field(default_factory=set)
    moods: Counter = field(default_factory=Counter)     # Nachrichten mit mindestens einem Treffer je Stimmung
    emotes: Counter = field(default_factory=Counter)    # einzelne Emotes/Wörter für die Notiz


class ChatMeter:
    """Sammelt Chat-Nachrichten in kurzen Zeitfenstern und liefert Signale.

    Signale pro Fenster:
      chat_rate   Nachrichten pro Minute
      chat_<mood> Anteil der Nachrichten mit Lach-, Wow-, Spannungs- oder Fail-Reaktion (nur wenn auffällig)
      chat_spike  Ausbruch: deutlich mehr Nachrichten als üblich oder eine Welle gleicher Reaktionen
    """

    def __init__(self, cfg: ChatCfg):
        self.cfg = cfg
        self.lookup: dict[str, str] = {}
        for mood, words in cfg.emotes.items():
            for w in words:
                self.lookup[w] = mood            # Emote-Namen sind case-sensitiv (KEKW ≠ kekw)
                self.lookup.setdefault(w.lower(), mood)
        self.baseline: float | None = None       # übliche Nachrichten pro Fenster (gleitender Mittelwert)
        self.last_spike = -1e18
        self.bucket = Bucket(time.time())
        self.last = {"rate": 0.0, "ratio": 0.0, "moods": {}, "top": []}

    def classify(self, text: str, emote_names: list[str] | None = None) -> tuple[set[str], list[str]]:
        moods: set[str] = set()
        hits: list[str] = []
        tokens = [_norm(t) for t in text.split()] + list(emote_names or [])
        for tok in tokens:
            if not tok:
                continue
            mood = self.lookup.get(tok) or self.lookup.get(tok.lower())
            if not mood:
                mood = next((m for m, p in PATTERNS.items() if p.match(tok)), None)
            if not mood:
                for ch in tok:  # Emojis stecken oft mitten im Wort („nice🔥“)
                    if ch.isalnum():
                        continue
                    mood = self.lookup.get(ch)
                    if mood:
                        break
            if mood:
                moods.add(mood)
                hits.append(tok)
        return moods, hits

    def add(self, text: str, user: str = "", emote_names: list[str] | None = None) -> None:
        b = self.bucket
        b.messages += 1
        if user:
            b.chatters.add(user)
        moods, hits = self.classify(text, emote_names)
        for m in moods:
            b.moods[m] += 1
        for h in hits[:3]:
            b.emotes[h] += 1

    def flush(self, now: float | None = None) -> list[Signal]:
        now = now or time.time()
        b, self.bucket = self.bucket, Bucket(now)
        span = max(1.0, now - b.t)
        out = [Signal(t=b.t, kind="chat_rate", value=round(b.messages * 60 / span, 1),
                      note=f"{len(b.chatters)} Chatter")]
        top = ", ".join(f"{e}×{n}" for e, n in b.emotes.most_common(3))
        n = max(1, b.messages)
        for mood, count in b.moods.items():
            share = count / n
            if count >= 3 and share >= 0.25:
                out.append(Signal(t=b.t, kind=f"chat_{mood}", value=round(share * 100), note=top))

        base = self.baseline if self.baseline is not None else float(b.messages)
        ratio = b.messages / max(base, 1.0)
        reaction = sum(WEIGHTS.get(m, 0.5) * c for m, c in b.moods.items())
        burst = b.messages >= self.cfg.min_messages and ratio >= self.cfg.spike_factor
        wave = reaction >= self.cfg.min_reactions and reaction / n >= 0.4 and ratio >= 1.3
        if (burst or wave) and b.t - self.last_spike >= self.cfg.cooldown_s and self.baseline is not None:
            self.last_spike = b.t
            moods = ", ".join(f"{LABELS.get(m, m)} {c}" for m, c in b.moods.most_common(2)) or "viele Nachrichten"
            out.append(Signal(t=b.t - self.cfg.delay_s, kind="chat_spike", value=round(ratio, 1),
                              note=f"{b.messages} Nachrichten in {span:.0f} s ({ratio:.1f}× üblich) · {moods} · {top}"))
        self.last = {"rate": out[0].value, "ratio": round(ratio, 1), "moods": dict(b.moods),
                     "top": [e for e, _ in b.emotes.most_common(3)]}
        # Ausbrüche nur langsam in den Mittelwert einfließen lassen, damit der nächste noch auffällt
        alpha = 0.02 if (burst or wave) else 0.08
        self.baseline = float(b.messages) if self.baseline is None else (1 - alpha) * self.baseline + alpha * b.messages
        return out

    def snapshot(self) -> dict:
        """Aktueller Stand für das Dashboard."""
        return {**self.last, "baseline_per_min": round((self.baseline or 0) * 60 / self.cfg.bucket_s, 1)}
