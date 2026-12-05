"""Bildspuren pro Clip wählbar (Editor): andere Spur oben/unten, Fallbacks."""
from clipit.models import Layout
from clipit.render import layout as lay

S = {"facecam": (1920, 1080), "game": (1920, 1080), "cam2": (1280, 720)}


def tracks(panels):
    return [p.track for p in panels]


def test_default_slots():
    assert tracks(lay.plan(Layout.split, 1080, 1920, S, None, None)) == ["facecam", "game"]
    assert tracks(lay.plan(Layout.game, 1080, 1920, S, None, None, {})) == ["game"]


def test_custom_slots():
    assert tracks(lay.plan(Layout.split, 1080, 1920, S, None, None, {"game": "cam2"})) == ["facecam", "cam2"]
    assert tracks(lay.plan(Layout.facecam, 1080, 1920, S, None, None, {"facecam": "cam2"})) == ["cam2"]
    p = lay.plan(Layout.split, 1080, 1920, S, None, None, {"facecam": "cam2"})[0]
    assert p.crop.w <= 1280 and p.crop.h <= 720


def test_fallbacks():
    # gleiche Spur oben und unten → nur ein Bild; fehlende Spur → die andere
    assert tracks(lay.plan(Layout.split, 1080, 1920, S, None, None, {"facecam": "game"})) == ["game"]
    assert tracks(lay.plan(Layout.split, 1080, 1920, {"facecam": (1920, 1080)}, None, None, {"game": "cam2"})) == ["facecam"]
    assert tracks(lay.plan(Layout.game, 1080, 1920, {"facecam": (1920, 1080)}, None, None)) == ["facecam"]
