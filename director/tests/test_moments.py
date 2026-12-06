"""Highlights-Seite: alle Vorschläge von Claude werden gemerkt, auch die ohne Clip."""
import asyncio

from fastapi.testclient import TestClient

from clipit.api.app import create_app
from clipit.models import Candidate, Source, Word
from clipit.worker import Director


def test_select_keeps_all_moments_and_button_makes_clip(cfg, monkeypatch):
    cfg.claude.min_score = 60
    d = Director(cfg)
    sid = d.db.stream_for(1000, 90)
    d.db.add_words(sid, [Word(t0=1000 + i, t1=1000.5 + i, text=f"wort{i}") for i in range(100)], "live")
    cands = [Candidate(start=1010, end=1040, score=80, title="Stark"),
             Candidate(start=1012, end=1041, score=70, title="Fast gleich"),
             Candidate(start=1060, end=1090, score=30, title="Schwach")]
    monkeypatch.setattr(d.selector, "candidates", lambda *a, **k: cands)
    made = asyncio.run(d.select(sid, 1000, 1100, Source.auto, "m", "{n}{existing}", 3))
    assert made == 1
    rows = {r["score"]: r for r in d.db.moments(sid)}
    assert rows[80]["status"] == "clip" and rows[80]["clip_id"]
    assert rows[70]["status"] == "duplicate" and rows[30]["status"] == "weak"

    client = TestClient(create_app(cfg, director=d))
    data = client.get(f"/api/moments?stream={sid}").json()
    weak = next(m for m in data["moments"] if m["score"] == 30)
    assert weak["status_label"] == "Unter Mindest-Score"
    assert weak["transcript"] and weak["transcript"][0]["text"].startswith("wort")
    assert client.post(f"/api/moments/{weak['id']}/clip").status_code == 200
    assert d.db.moment(rows[30]["id"])["status"] == "clip"
    clip = d.db.clip(d.db.moment(rows[30]["id"])["clip_id"])
    assert clip.source == Source.manual and clip.title == "Schwach"
    # zweiter Klick legt keinen weiteren Clip an
    again = asyncio.run(d.clip_from_moment(rows[30]["id"]))
    assert again.id == clip.id
