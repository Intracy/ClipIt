"""Bereitet einen Clip für DaVinci Resolve vor.

Resolve kann keine FFmpeg-Concat-Listen lesen. Deshalb schneidet ClipIt pro Abschnitt
(Cold Open, Hauptteil) und Spur ein Stück Quellmaterial als ProRes heraus, legt die Untertitel
als ProRes-4444-Ebene mit Alphakanal daneben und schreibt ein Manifest mit allen Positionen.
build_timeline.py baut daraus die Timeline, mit Facecam, Game und Untertiteln auf getrennten Spuren.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import media
from ..config import RenderCfg
from ..ingest.segments import cut_for
from ..models import Recipe
from ..render import captions as cap
from ..render import layout as lay
from ..render.ffmpeg_render import FONTS_DIR, TrackSource
from .build_timeline import transform_for  # noqa: F401 – gemeinsame Rechnung, für Tests importierbar


def export(recipe: Recipe, sources: dict[str, TrackSource], cfg: RenderCfg, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    W, H, fps = cfg.width, cfg.height, cfg.fps
    sizes = {t: s.size() for t, s in sources.items() if s.video and s.size()}
    panels = lay.plan(recipe.layout, W, H, sizes, recipe.facecam_crop, recipe.game_crop, recipe.panel_tracks)
    manifest: dict = {"id": recipe.id, "title": recipe.title or recipe.id, "width": W, "height": H, "fps": fps,
                      "game_volume_db": _db(cfg.game_volume), "sections": [], "panels": [], "captions": None, "srt": None}
    for p in panels:
        w, h = sizes[p.track]
        manifest["panels"].append({"track": p.track, "src_w": w, "src_h": h,
                                   "crop": vars(p.crop), "dest": vars(p.dest)})

    for i, r in enumerate(recipe.ranges()):
        section = {"name": "Cold Open" if (recipe.cold_open and i == 0) else "Hauptteil", "duration": r.duration, "files": {}}
        for track, src in sources.items():
            cut = cut_for(src.covering(r), r.start, r.end, folder / "tmp", f"{track}_{i}", src.offset)
            if not cut:
                continue
            out = folder / f"{i:02d}_{track}.{'mov' if src.video else 'wav'}"
            cmd = [media.FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-ss", f"{cut.offset:.3f}",
                   "-t", f"{r.duration:.3f}", "-i", str(cut.concat)]
            if src.video:
                cmd += ["-r", str(fps), "-c:v", "prores_ks", "-profile:v", "1", "-c:a", "pcm_s16le", "-ar", "48000", str(out)]
            else:
                cmd += ["-vn", "-c:a", "pcm_s16le", "-ar", "48000", str(out)]
            media.run(cmd, timeout=900)
            section["files"][track] = str(out.resolve())
        manifest["sections"].append(section)

    total = recipe.output_duration()
    if recipe.captions_enabled and (recipe.captions or recipe.hook_text):
        ass = cap.build_ass(recipe.captions, recipe.ranges(), W, H, lay.caption_y(panels, H),
                            font=recipe.caption_font or cfg.font, size=cfg.caption_size,
                            max_chars=recipe.caption_max_chars or cfg.caption_max_chars, hook_text=recipe.hook_text,
                            speaker_colors=recipe.speaker_colors, main_speaker=cfg.main_speaker)
        (folder / "captions.ass").write_text(ass, encoding="utf-8")
        fonts = f":fontsdir={FONTS_DIR.as_posix()}" if FONTS_DIR.exists() else ""
        out = folder / "captions_alpha.mov"
        media.run([media.FFMPEG, "-v", "error", "-y", "-f", "lavfi",
                   "-i", f"color=c=black@0.0:s={W}x{H}:r={fps}:d={total:.3f},format=rgba",
                   "-vf", f"ass=captions.ass:alpha=1{fonts}", "-c:v", "prores_ks", "-profile:v", "4444",
                   "-pix_fmt", "yuva444p10le", str(out)], timeout=900, cwd=folder)
        manifest["captions"] = str(out.resolve())
        srt = folder / "captions.srt"
        srt.write_text(cap.build_srt(recipe.captions, recipe.ranges()), encoding="utf-8")
        manifest["srt"] = str(srt.resolve())

    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _db(gain: float) -> float:
    import math

    return round(20 * math.log10(max(gain, 1e-4)), 2)

