"""Claude-Aufruf: festes Antwortformat, Abbruch/Ablehnung als Fehler, Standardpreise."""
import json
from types import SimpleNamespace as NS

import pytest

from clipit.config import ClaudeCfg, RenderCfg
from clipit.highlights.claude import CANDIDATE_SCHEMA, AnswerError, ClaudeSelector, answer_text
from clipit.models import Source, Word


class FakeMessages:
    def __init__(self, msg):
        self.msg, self.calls = msg, []

    def create(self, **kw):
        self.calls.append(kw)
        return self.msg


class FakeDb:
    def __init__(self):
        self.costs = []

    def cost_today(self):
        return 0.0

    def add_cost(self, *a):
        self.costs.append(a)


def msg(text, stop="end_turn"):
    return NS(stop_reason=stop, stop_details=None, usage=NS(input_tokens=1_000_000, output_tokens=100_000),
              content=[NS(type="thinking", thinking=""), NS(type="text", text=text)])


def selector(m, prices=None):
    sel = ClaudeSelector(ClaudeCfg(), RenderCfg(), FakeDb(), prices)
    fake = FakeMessages(m)
    sel._client = NS(messages=fake)
    return sel, fake


ANSWER = {"kandidaten": [{"start": "00:00:10.0", "ende": "00:00:40.0", "hook_start": None, "hook_ende": None,
                          "cold_open": False, "layout": "facecam", "titel": "Test", "hook_text": "Hook",
                          "score": 80, "begruendung": "gut", "warnung": ""}]}


def test_candidates_use_schema_and_enough_tokens():
    sel, fake = selector(msg(json.dumps(ANSWER)))
    words = [Word(t0=1000 + i, t1=1000.5 + i, text=f"w{i}") for i in range(60)]
    cands = sel.candidates("Aufgabe", words, [], 1000, Source.auto, "claude-sonnet-5-5", [])
    assert len(cands) == 1 and cands[0].score == 80
    call = fake.calls[0]
    assert call["max_tokens"] >= 16000
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": CANDIDATE_SCHEMA}
    assert call["output_config"]["effort"] == "medium"


def test_truncated_answer_is_an_error_not_silence():
    sel, _ = selector(msg('{"kandidaten": [', stop="max_tokens"))
    with pytest.raises(AnswerError, match="abgeschnitten"):
        sel.candidates("A", [], [], 0, Source.auto, "claude-sonnet-5-5", [])


def test_refusal_is_an_error():
    with pytest.raises(AnswerError, match="abgelehnt"):
        answer_text(NS(stop_reason="refusal", stop_details=NS(category="cyber"), content=[]))


def test_default_prices_count_costs():
    sel, _ = selector(msg(json.dumps(ANSWER)))
    sel.candidates("A", [], [], 0, Source.auto, "claude-sonnet-5-5", [])
    # 1 Mio. Eingabe × 2 $ + 0,1 Mio. Ausgabe × 10 $
    assert sel.db.costs[0][3] == pytest.approx(3.0)


def test_own_prices_win():
    sel, _ = selector(msg(json.dumps(ANSWER)), prices={"claude-sonnet-5-5": (1.0, 1.0)})
    sel.candidates("A", [], [], 0, Source.auto, "claude-sonnet-5-5", [])
    assert sel.db.costs[0][3] == pytest.approx(1.1)
