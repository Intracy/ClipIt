"""Bildaufteilung für 9:16. Reine Geometrie, damit FFmpeg und Resolve dieselben Zahlen nutzen."""
from __future__ import annotations

from dataclasses import dataclass

from ..models import Layout

# Anteil der Facecam an der Höhe im Split-Layout. 0.4 ergibt 1080×768 oben und 1080×1152 unten.
SPLIT_FACECAM_SHARE = 0.4


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class Panel:
    track: str          # Spur (Rolle), deren Bild hier liegt – meist "facecam" oder "game"
    crop: Box           # Ausschnitt in Quellpixeln
    dest: Box           # Ziel im 1080×1920-Bild


def _even(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def fit_crop(src_w: int, src_h: int, roi: list[float] | None, aspect: float) -> Box:
    """Größter Ausschnitt mit Seitenverhältnis `aspect` (B/H), mittig im Interessensbereich.

    roi: (x, y, w, h) als Anteil der Quelle. Ist der Bereich zu schmal oder zu flach,
    wächst der Ausschnitt symmetrisch und wird an den Bildrand geschoben.
    """
    rx, ry, rw, rh = roi or (0.0, 0.0, 1.0, 1.0)
    bx, by, bw, bh = rx * src_w, ry * src_h, rw * src_w, rh * src_h
    if bw / bh > aspect:
        w, h = bh * aspect, bh
    else:
        w, h = bw, bw / aspect
    w, h = min(w, src_w), min(h, src_h)
    if w / h > aspect:
        w = h * aspect
    else:
        h = w / aspect
    cx, cy = bx + bw / 2, by + bh / 2
    x = min(max(0.0, cx - w / 2), src_w - w)
    y = min(max(0.0, cy - h / 2), src_h - h)
    w_i, h_i = _even(w), _even(h)
    x_i = min(int(x) // 2 * 2, max(0, src_w - w_i))
    y_i = min(int(y) // 2 * 2, max(0, src_h - h_i))
    return Box(x_i, y_i, min(w_i, src_w), min(h_i, src_h))


def plan(layout: Layout, out_w: int, out_h: int, sizes: dict[str, tuple[int, int]],
         facecam_roi: list[float] | None, game_roi: list[float] | None,
         slots: dict[str, str] | None = None) -> list[Panel]:
    """Liefert die Panels für ein Layout. `sizes` enthält nur vorhandene Videospuren.

    slots ordnet den Bildbereichen eine Spur zu: "facecam" = oben bzw. „Nur Facecam“, "game" = unten bzw.
    „Nur Game“. Ohne Angabe liegt dort die gleichnamige Spur."""
    top = (slots or {}).get("facecam") or "facecam"
    bottom = (slots or {}).get("game") or "game"
    if top == bottom and layout == Layout.split:
        layout = Layout.facecam
    if layout == Layout.split and not (top in sizes and bottom in sizes):
        layout = Layout.facecam if top in sizes else Layout.game
    if layout == Layout.facecam and top not in sizes:
        layout = Layout.game
    if layout == Layout.game and bottom not in sizes:
        layout = Layout.facecam
    if not sizes or (top not in sizes and bottom not in sizes):
        raise ValueError("Keine Videospur vorhanden")

    if layout == Layout.split:
        top_h = _even(out_h * SPLIT_FACECAM_SHARE)
        bot_h = out_h - top_h
        fw, fh = sizes[top]
        gw, gh = sizes[bottom]
        return [
            Panel(top, fit_crop(fw, fh, facecam_roi, out_w / top_h), Box(0, 0, out_w, top_h)),
            Panel(bottom, fit_crop(gw, gh, game_roi, out_w / bot_h), Box(0, top_h, out_w, bot_h)),
        ]
    track, roi = (top, facecam_roi) if layout == Layout.facecam else (bottom, game_roi)
    w, h = sizes[track]
    return [Panel(track, fit_crop(w, h, roi, out_w / out_h), Box(0, 0, out_w, out_h))]


def caption_y(panels: list[Panel], out_h: int) -> int:
    """Untertitel in der Bildmitte: im Split auf der Naht zwischen Facecam und Game."""
    if len(panels) == 2:
        return panels[1].dest.y
    return int(out_h * 0.62)
