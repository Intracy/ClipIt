"""Kandidaten zusammenführen: Duplikate, Budget, Mindest-Score."""
from __future__ import annotations

from ..models import Candidate, Recipe, Source

MANUAL = {Source.deck, Source.voice, Source.viewer, Source.manual}


def dedupe(cands: list[Candidate], existing: list[Recipe], iou: float = 0.4) -> list[Candidate]:
    """Entfernt Kandidaten, die sich stark mit vorhandenen Clips oder untereinander überschneiden."""
    taken = [Candidate(start=r.main.start, end=r.main.end, score=r.score) for r in existing]
    out: list[Candidate] = []
    for c in sorted(cands, key=lambda c: (c.source not in MANUAL, -c.score)):
        if any(c.overlap(t) >= iou for t in taken):
            continue
        taken.append(c)
        out.append(c)
    return out


def apply_budget(cands: list[Candidate], existing_auto: int, budget: int, min_score: int) -> list[Candidate]:
    """Manuelle Auslöser immer, automatische nur über Mindest-Score und im Budget."""
    manual = [c for c in cands if c.source in MANUAL]
    auto = sorted((c for c in cands if c.source not in MANUAL and c.score >= min_score), key=lambda c: -c.score)
    room = max(0, budget - existing_auto)
    return manual + auto[:room]
