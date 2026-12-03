"""Claude-Anbindung: Fenster rein, Kandidaten raus."""
from __future__ import annotations

import json
import logging
import re

from ..config import ClaudeCfg, RenderCfg, secret
from ..models import Candidate, Layout, Signal, Source, Word
from . import prompts

log = logging.getLogger(__name__)


class BudgetExceeded(RuntimeError):
    pass


def extract_json(text: str) -> dict:
    """Robust gegen Code-Zäune und Vor-/Nachtext."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("Keine JSON-Antwort")
    return json.loads(m.group(0))


def parse_candidates(data: dict, stream_start: float, source: Source, max_s: float,
                     words: list[Word] | None = None) -> list[Candidate]:
    out: list[Candidate] = []
    for k in data.get("kandidaten", []):
        try:
            s, e = prompts.parse_t(k["start"]), prompts.parse_t(k["ende"])
        except (KeyError, ValueError, TypeError):
            continue
        if s is None or e is None or e <= s:
            continue
        hs, he = prompts.parse_t(k.get("hook_start")), prompts.parse_t(k.get("hook_ende"))
        start, end = stream_start + s, stream_start + e
        if words:
            start, end = snap_to_words(start, end, words)
        cold = bool(k.get("cold_open")) and hs is not None and he is not None and he > hs
        hook_dur = (he - hs) if cold else 0.0
        if end - start + hook_dur > max_s:
            end = start + max_s - hook_dur
        try:
            layout = Layout(k.get("layout", "split"))
        except ValueError:
            layout = Layout.split
        reason = str(k.get("begruendung", ""))
        if k.get("warnung"):
            reason += f" ⚠ {k['warnung']}"
        out.append(Candidate(start=start, end=end,
                             hook_start=stream_start + hs if cold else None,
                             hook_end=stream_start + he if cold else None,
                             cold_open=cold, title=str(k.get("titel", ""))[:80], hook_text=str(k.get("hook_text", ""))[:60],
                             score=int(max(0, min(100, int(k.get("score", 0))))), reason=reason[:400],
                             layout=layout, source=source))
    return out


def snap_to_words(start: float, end: float, words: list[Word], pad: float = 0.25) -> tuple[float, float]:
    """Einstieg auf den Anfang des nächsten Worts, Ausstieg auf das Ende des letzten Worts legen."""
    inside = sorted((w for w in words if w.t1 > start and w.t0 < end), key=lambda w: w.t0)
    if not inside:
        return start, end
    starts = [w for w in inside if w.t0 >= start - 0.5]
    ends = [w for w in inside if w.t1 <= end + 0.5]
    s = starts[0].t0 if starts else start
    e = ends[-1].t1 if ends else end
    return s - pad, e + pad


class ClaudeSelector:
    def __init__(self, cfg: ClaudeCfg, render: RenderCfg, db=None, prices: dict | None = None):
        self.cfg = cfg
        self.render = render
        self.db = db
        self.prices = prices or {}
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(api_key=secret("ANTHROPIC_API_KEY") or None)
        return self._client

    def _check_budget(self) -> None:
        if self.db and self.cfg.daily_cost_limit_usd and self.db.cost_today() >= self.cfg.daily_cost_limit_usd:
            raise BudgetExceeded(f"Tagesbudget von {self.cfg.daily_cost_limit_usd} $ erreicht")

    def record(self, model: str, usage) -> None:
        if self.db and usage:
            pin, pout = self.prices.get(model, (0.0, 0.0))
            usd = usage.input_tokens / 1e6 * pin + usage.output_tokens / 1e6 * pout
            self.db.add_cost(model, usage.input_tokens, usage.output_tokens, usd)

    def ask(self, model: str, user: str, max_tokens: int = 2000) -> str:
        self._check_budget()
        system = prompts.SYSTEM.format(target_min=int(self.render.target_min_seconds),
                                       target_max=int(self.render.target_max_seconds), max_s=int(self.render.max_seconds))
        msg = self.client.messages.create(model=model, max_tokens=max_tokens, system=system,
                                          messages=[{"role": "user", "content": user}])
        self.record(model, getattr(msg, "usage", None))
        return "".join(getattr(b, "text", "") for b in msg.content)

    def candidates(self, task: str, words: list[Word], signals: list[Signal], stream_start: float,
                   source: Source, model: str, examples: list[dict], game: str = "") -> list[Candidate]:
        user = prompts.user_message(task, prompts.transcript_lines(words, stream_start),
                                    prompts.signal_lines(signals, stream_start), examples, game)
        text = self.ask(model, user)
        try:
            data = extract_json(text)
        except (ValueError, json.JSONDecodeError) as e:
            log.warning("Antwort nicht lesbar: %s", e)
            return []
        return parse_candidates(data, stream_start, source, self.render.max_seconds, words)
