from clipit.highlights import prompts
from clipit.highlights.claude import extract_json, parse_candidates, snap_to_words
from clipit.highlights.selector import apply_budget, dedupe
from clipit.models import Candidate, Range, Recipe, Signal, Source, Word


def test_time_roundtrip():
    assert prompts.parse_t(prompts.fmt_t(3723.4)) == 3723.4
    assert prompts.parse_t("[01:02.5]") == 62.5
    assert prompts.parse_t("null") is None


def test_transcript_lines_groups_speakers():
    ws = [Word(t0=1000, t1=1000.3, text="Hallo"), Word(t0=1000.4, t1=1000.8, text="Chat"),
          Word(t0=1001, t1=1001.5, text="Moin", speaker="Gäste")]
    text = prompts.transcript_lines(ws, 1000)
    assert text.splitlines() == ["[00:00:00.0] Tobias: Hallo Chat", "[00:00:01.0] Gäste: Moin"]


def test_signal_lines_filters_quiet_chat():
    sigs = [Signal(t=1010, kind="chat_rate", value=5), Signal(t=1020, kind="deck")]
    assert prompts.signal_lines(sigs, 1000) == "[00:00:20.0] STREAM-DECK-DRUCK"


def test_parse_candidates_cold_open_and_cap():
    raw = """Hier: ```json
    {"kandidaten": [{"start": "00:01:00.0", "ende": "00:02:30.0", "hook_start": "00:02:00.0", "hook_ende": "00:02:02.0",
    "cold_open": true, "layout": "facecam", "titel": "Test", "hook_text": "Wow", "score": 88, "begruendung": "gut",
    "warnung": "Mail sichtbar"}, {"start": "kaputt"}]}```"""
    cands = parse_candidates(extract_json(raw), 1000, Source.auto, 60)
    assert len(cands) == 1
    c = cands[0]
    assert c.cold_open and c.hook_start == 1120 and c.end - c.start + 2 <= 60.0001
    assert "Mail sichtbar" in c.reason and c.layout.value == "facecam"


def test_snap_to_words():
    ws = [Word(t0=10.2, t1=10.5, text="a"), Word(t0=14.0, t1=14.6, text="b")]
    s, e = snap_to_words(10.0, 15.0, ws)
    assert abs(s - 9.95) < 1e-6 and abs(e - 14.85) < 1e-6


def test_dedupe_prefers_manual_and_budget():
    existing = [Recipe(stream_id="s", main=Range(start=0, end=30))]
    cands = [Candidate(start=5, end=30, score=90), Candidate(start=100, end=130, score=70),
             Candidate(start=101, end=129, score=10, source=Source.deck), Candidate(start=200, end=220, score=40)]
    out = dedupe(cands, existing)
    assert [c.source for c in out][0] == Source.deck and all(c.start != 5 for c in out)
    budgeted = apply_budget(out, existing_auto=11, budget=12, min_score=60)
    assert len([c for c in budgeted if c.source == Source.auto]) <= 1
    assert any(c.source == Source.deck for c in budgeted)
