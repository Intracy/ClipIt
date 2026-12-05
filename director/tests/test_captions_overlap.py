"""Regression: Untertitel lagen übereinander – doppelte Wörter aus zwei ISO-Spuren und Gruppen ohne Kürzung."""
import re

from clipit.models import CaptionWord, Range
from clipit.render import captions as cap


def _events(ass: str):
    out = []
    for line in ass.splitlines():
        if line.startswith("Dialogue: 1,"):
            p = line.split(",", 9)
            sec = lambda s: (lambda h, m, x: int(h) * 3600 + int(m) * 60 + float(x))(*s.split(":"))
            out.append((sec(p[1]), sec(p[2]), re.sub(r"\{[^}]*\}", "", p[9]).strip()))
    return out


def test_no_overlapping_captions_with_duplicate_tracks():
    base = 1000.0
    said = [("Ja", 0.0, 0.2), ("du", 0.2, 0.4), ("meine", 0.4, 0.8), ("Güte,", 0.8, 1.4),
            ("warum", 1.5, 1.8), ("hat", 1.8, 2.0), ("man", 2.0, 2.2), ("damals", 2.2, 2.6), ("nicht.", 2.6, 3.2)]
    words = [CaptionWord(t0=base + a, t1=base + b, text=t, speaker="Tobias") for t, a, b in said]
    # dieselben Wörter noch einmal aus der Gäste-Spur, 170 ms später, in anderer Reihenfolge geliefert
    words += [CaptionWord(t0=base + a + 0.17, t1=base + b + 0.17, text=t, speaker="Gast") for t, a, b in reversed(said)]
    ev = _events(cap.build_ass(words, [Range(start=base, end=base + 4)], 1080, 1920, 1400))
    assert all(b[0] >= a[1] - 1e-6 for a, b in zip(ev, ev[1:])), ev
    assert all(e[1] > e[0] for e in ev)
    shown = " ".join(e[2] for e in ev)
    assert shown.count("GÜTE,") == 3   # einmal pro Wort der Dreiergruppe, nicht doppelt


def test_srt_groups_do_not_overlap():
    w = [CaptionWord(t0=10 + i * 0.3, t1=10 + i * 0.3 + 1.0, text=f"w{i}") for i in range(14)]
    srt = cap.build_srt(w, [Range(start=10, end=16)])
    times = re.findall(r"(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})", srt)
    ms = lambda h, m, s, f: ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(f)
    spans = [(ms(*t[:4]), ms(*t[4:])) for t in times]
    assert all(b[0] >= a[1] for a, b in zip(spans, spans[1:])), spans
