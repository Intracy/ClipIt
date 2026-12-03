import asyncio

from clipit.models import Range, Recipe, Source
from clipit.signals.twitch import Twitch
from clipit.worker import Director


def test_clips_since_uses_vod_offset_or_estimate(monkeypatch):
    tw = Twitch.__new__(Twitch)
    tw.user_id = "1"

    async def fake_req(method, path, **kw):
        return {"data": [
            {"id": "A", "duration": 30, "vod_offset": 600, "created_at": "2026-12-03T20:20:00Z", "title": "LOL", "creator_name": "x"},
            {"id": "B", "duration": 20, "vod_offset": None, "created_at": "2026-12-03T20:20:00Z", "title": "W", "creator_name": "y"},
        ]}

    monkeypatch.setattr(tw, "_req", fake_req)
    clips = asyncio.run(tw.clips_since(0, twitch_started=1000.0, latency_s=4))
    a, b = clips
    assert a["exact"] and a["start"] == 1600 and a["end"] == 1630
    from clipit.signals.twitch import _ts
    assert not b["exact"] and b["end"] == _ts("2026-12-03T20:20:00Z") - 4


def test_viewer_clips_merge(cfg):
    d = Director(cfg)
    sid = d.db.stream_for(1000, 90)
    base = {"creator": "anna", "title": "krass", "exact": True, "url": "https://clips.twitch.tv/x"}

    async def run():
        await d.add_viewer_clip(sid, {**base, "id": "c1", "start": 1100, "end": 1130})
        await d.add_viewer_clip(sid, {**base, "id": "c2", "creator": "ben", "start": 1105, "end": 1135})
        assert len(d.moments) == 1 and "c2" in d.moments[0].note
        r = Recipe(stream_id=sid, source=Source.viewer, main=Range(start=1100, end=1130), score=60)
        d.db.save_clip(r)
        d.moments.clear()
        await d.add_viewer_clip(sid, {**base, "id": "c3", "start": 1102, "end": 1128})
        assert not d.moments
        r2 = d.db.clip(r.id)
        assert r2.score == 65 and "twitch-clip:c3" in r2.reason

    asyncio.run(run())
