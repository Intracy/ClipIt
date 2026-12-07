"""Untertitel im fertigen Clip: Schrift und Zeichen pro Einblendung je Clip wählbar, Text korrigierbar."""
import asyncio
import re

from clipit.models import CaptionWord, Range, Recipe
from clipit.render import captions as cap


def _shown(ass: str) -> set[str]:
    return {re.sub(r"\{[^}]*\}", "", line.split(",", 9)[9]).strip()
            for line in ass.splitlines() if line.startswith("Dialogue: 1,")}


def _words():
    said = ["Das", "war", "wirklich", "ein", "unglaublicher", "Sprung"]
    return [CaptionWord(t0=100 + i * 0.3, t1=100 + i * 0.3 + 0.28, text=t) for i, t in enumerate(said)]


def test_max_chars_controls_line_length():
    span = [Range(start=100, end=102)]
    short = _shown(cap.build_ass(_words(), span, 1080, 1920, 1400, max_chars=8))
    wide = _shown(cap.build_ass(_words(), span, 1080, 1920, 1400, max_chars=40))
    assert max(len(s) for s in short) < max(len(s) for s in wide)
    assert all(len(s) <= 13 for s in short)            # längstes Einzelwort darf allein stehen
    assert "DAS WAR WIRKLICH" in wide


def test_font_lands_in_style():
    ass = cap.build_ass(_words(), [Range(start=100, end=102)], 1080, 1920, 1400, font="Impact")
    assert "Style: Cap,Impact," in ass


def test_bundled_font_always_offered():
    assert cap.available_fonts()[0] == "Space Grotesk"


def test_update_accepts_caption_style_and_text(cfg):
    from clipit.worker import Director

    d = Director(cfg)
    r = Recipe(stream_id="s1", main=Range(start=100, end=102), captions=_words())
    d.db.save_clip(r)
    fixed = [w.model_copy(update={"text": "Sprung!"}) if w.text == "Sprung" else w for w in r.captions]
    new = asyncio.run(d.update(r.id, {"caption_font": "Impact", "caption_max_chars": 24,
                                      "captions": [w.model_dump() for w in fixed]}))
    assert (new.caption_font, new.caption_max_chars) == ("Impact", 24)
    assert new.captions[-1].text == "Sprung!"
    assert new.version == r.version + 1
