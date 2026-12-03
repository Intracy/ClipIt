from clipit.models import CaptionWord, Layout, Range
from clipit.render import captions as cap
from clipit.render import layout as lay
from clipit.resolve.export import transform_for


def test_fit_crop_aspect_and_bounds():
    box = lay.fit_crop(1920, 1080, [0.2, 0, 0.6, 1], 1080 / 1152)
    assert abs(box.w / box.h - 1080 / 1152) < 0.01
    assert box.x >= 0 and box.y >= 0 and box.x + box.w <= 1920 and box.h <= 1080


def test_fit_crop_pushes_to_edge():
    box = lay.fit_crop(1920, 1080, [0.95, 0.0, 0.05, 1.0], 9 / 16)
    assert box.x + box.w <= 1920


def test_plan_split_and_fallbacks():
    sizes = {"facecam": (1280, 720), "game": (1920, 1080)}
    p = lay.plan(Layout.split, 1080, 1920, sizes, None, None)
    assert [x.track for x in p] == ["facecam", "game"]
    assert p[0].dest.h + p[1].dest.h == 1920
    assert lay.plan(Layout.split, 1080, 1920, {"facecam": (1280, 720)}, None, None)[0].track == "facecam"
    assert lay.plan(Layout.facecam, 1080, 1920, {"game": (1920, 1080)}, None, None)[0].track == "game"


def test_resolve_transform_centers_panel():
    # Volles 1080x1920-Bild aus einer 1080x1920-Quelle: keine Verschiebung, Zoom 1
    panel = {"src_w": 1080, "src_h": 1920, "crop": {"x": 0, "y": 0, "w": 1080, "h": 1920},
             "dest": {"x": 0, "y": 0, "w": 1080, "h": 1920}}
    t = transform_for(panel, 1080, 1920)
    assert t["ZoomX"] == 1 and t["Pan"] == 0 and t["Tilt"] == 0
    # Facecam oben: Mitte des Ziels liegt 576 px über der Bildmitte
    panel = {"src_w": 1280, "src_h": 720, "crop": {"x": 0, "y": 0, "w": 1280, "h": 720},
             "dest": {"x": 0, "y": 0, "w": 1080, "h": 768}}
    t = transform_for(panel, 1080, 1920)
    assert t["Tilt"] == 576 and t["Pan"] == 0


def words():
    return [CaptionWord(t0=100 + i * 0.4, t1=100 + i * 0.4 + 0.3, text=w)
            for i, w in enumerate("das ist ja wohl der wahnsinn hier".split())]


def test_place_maps_cold_open_first():
    ranges = [Range(start=101.6, end=102.4), Range(start=100.0, end=103.0)]
    placed = cap.place(words(), ranges)
    assert placed[0].text in ("der", "wohl") and placed[0].t0 < 0.8
    assert any(p.text == "das" and abs(p.t0 - 0.8) < 0.01 for p in placed)


def test_group_and_ass():
    ass = cap.build_ass(words(), [Range(start=100, end=103)], 1080, 1920, 960, hook_text="Achtung")
    assert "PlayResX: 1080" in ass and "ACHTUNG" in ass and "WAHNSINN" in ass
    assert ass.count("Dialogue: 1,") == 7  # ein Ereignis pro Wort
    srt = cap.build_srt(words(), [Range(start=100, end=103)])
    assert srt.startswith("1\n00:00:00,000 -->")


def test_ass_color():
    assert cap.ass_color("#b794ff") == "&H00FF94B7"
