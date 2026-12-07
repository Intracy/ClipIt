"""Rendert ein Clip-Rezept mit FFmpeg: Zuschnitt, Untertitel, Lautheit, Cold Open."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .. import media
from ..config import RenderCfg
from ..ingest.segments import cut_for
from ..models import Layout, Range, Recipe
from . import captions as cap
from . import layout as lay

log = logging.getLogger(__name__)
FONTS_DIR = cap.FONTS_DIR


@dataclass
class TrackSource:
    """Segmente einer Spur. offset: gemessener Versatz zur Facecam in Sekunden."""
    segments: list[dict]
    offset: float = 0.0
    video: bool = True
    _size: tuple[int, int] | None = field(default=None, repr=False)

    def covering(self, r: Range, pad: float = 1.0) -> list[dict]:
        out = []
        for s in self.segments:
            t0 = s["t0"] + self.offset
            t1 = (s["t1"] if s["t1"] is not None else float("inf")) + self.offset
            if t1 > r.start - pad and t0 < r.end + pad:
                out.append(s)
        return out

    def size(self) -> tuple[int, int] | None:
        if self._size is None and self.video and self.segments:
            try:
                self._size = media.video_size(self.segments[0]["path"])
            except media.MediaError:
                self.video = False
        return self._size


def pick_video_encoder(cfg: RenderCfg) -> list[str]:
    if media.has_encoder(cfg.video_codec):
        if cfg.video_codec.endswith("videotoolbox"):
            return ["-c:v", cfg.video_codec, "-b:v", cfg.video_bitrate, "-maxrate", cfg.video_bitrate, "-allow_sw", "1",
                    "-tag:v", "avc1" if "h264" in cfg.video_codec else "hvc1"]
        return ["-c:v", cfg.video_codec, "-b:v", cfg.video_bitrate]
    log.info("Encoder %s fehlt, nutze libx264", cfg.video_codec)
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]


def build_command(recipe: Recipe, sources: dict[str, TrackSource], cfg: RenderCfg, workdir: Path, out: Path,
                  game_volume: float | None = None, extra: list | None = None) -> tuple[list[str], str]:
    """Erzeugt den FFmpeg-Aufruf und den Inhalt der ASS-Datei."""
    workdir.mkdir(parents=True, exist_ok=True)
    W, H, fps = cfg.width, cfg.height, cfg.fps
    sizes = {t: s.size() for t, s in sources.items() if s.video and s.size()}
    panels = lay.plan(recipe.layout, W, H, sizes, recipe.facecam_crop, recipe.game_crop, recipe.panel_tracks)
    gv = cfg.game_volume if game_volume is None else game_volume

    args: list[str] = [media.FFMPEG, "-hide_banner", "-v", "error", "-y"]
    n_in = 0
    filters: list[str] = []
    seg_labels: list[str] = []
    for i, r in enumerate(recipe.ranges()):
        idx: dict[str, int] = {}
        for track, src in sources.items():
            segs = src.covering(r)
            cut = cut_for(segs, r.start, r.end, workdir, f"{track}_{i}", src.offset)
            if not cut:
                continue
            args += ["-f", "concat", "-safe", "0", "-ss", f"{cut.offset:.3f}", "-t", f"{r.duration:.3f}", "-i", str(cut.concat)]
            idx[track] = n_in
            n_in += 1
        vparts = []
        for p in panels:
            if p.track not in idx:
                raise media.MediaError(f"Spur {p.track} fehlt für {r.start:.1f}")
            c = p.crop
            lbl = f"v{i}{p.track}"
            filters.append(f"[{idx[p.track]}:v]setpts=PTS-STARTPTS,fps={fps},crop={c.w}:{c.h}:{c.x}:{c.y},"
                           f"scale={p.dest.w}:{p.dest.h}:flags=lanczos,setsar=1[{lbl}]")
            vparts.append(f"[{lbl}]")
        if len(vparts) == 2:
            filters.append(f"{''.join(vparts)}vstack=inputs=2[v{i}]")
        else:
            filters.append(f"{vparts[0]}null[v{i}]")
        aparts = []
        core = cfg.core_mix or {}
        mix = [(r, gv if r == "game" else core.get(r, 1.0)) for r in ("facecam", "game", "guests")
               if r not in cfg.core_muted] + \
            [(e.id, e.volume) for e in (extra or []) if e.mix and e.id in sources]
        for track, vol in mix:
            if track in idx and media.has_audio(sources[track].segments[0]["path"]):
                lbl = f"a{i}{track}"
                filters.append(f"[{idx[track]}:a]asetpts=PTS-STARTPTS,aresample=48000,volume={vol}[{lbl}]")
                aparts.append(f"[{lbl}]")
        if not aparts:
            filters.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{r.duration:.3f}[a{i}]")
        elif len(aparts) == 1:
            filters.append(f"{aparts[0]}anull[a{i}]")
        else:
            filters.append(f"{''.join(aparts)}amix=inputs={len(aparts)}:normalize=0:duration=first[a{i}]")
        seg_labels.append(f"[v{i}][a{i}]")

    n = len(seg_labels)
    filters.append(f"{''.join(seg_labels)}concat=n={n}:v=1:a=1[vc][ac]")

    ass = ""
    vout = "[vc]"
    if recipe.captions_enabled and (recipe.captions or recipe.hook_text):
        ass = cap.build_ass(recipe.captions, recipe.ranges(), W, H, lay.caption_y(panels, H),
                            font=recipe.caption_font or cfg.font, size=cfg.caption_size,
                            max_chars=recipe.caption_max_chars or cfg.caption_max_chars, hook_text=recipe.hook_text,
                            speaker_colors=recipe.speaker_colors, main_speaker=cfg.main_speaker)
        (workdir / "captions.ass").write_text(ass, encoding="utf-8")
        fonts = f":fontsdir={FONTS_DIR.as_posix()}" if FONTS_DIR.exists() else ""
        # Relativer Dateiname, weil FFmpeg im Arbeitsordner läuft (spart das Escaping von Pfaden im Filter).
        filters.append(f"[vc]ass=filename=captions.ass{fonts}[vs]")
        vout = "[vs]"
    filters.append(f"{vout}format=yuv420p[vout]")
    filters.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")

    graph = ";\n".join(filters)
    # filter.txt nur noch zur Fehlersuche. Der Graph geht direkt als Argument an FFmpeg: -filter_complex_script
    # gibt es seit FFmpeg 9 nicht mehr, die Ersatz-Schreibweise -/filter_complex erst ab FFmpeg 7.
    # Ohne Shell ist kein Escaping nötig, und die Länge liegt weit unter ARG_MAX.
    (workdir / "filter.txt").write_text(graph, encoding="utf-8")
    args += ["-filter_complex", graph, "-map", "[vout]", "-map", "[aout]"]
    args += pick_video_encoder(cfg)
    args += ["-r", str(fps), "-g", str(fps * 2), "-c:a", "aac", "-b:a", cfg.audio_bitrate,
             "-movflags", "+faststart", str(out)]
    return args, ass


def render(recipe: Recipe, sources: dict[str, TrackSource], cfg: RenderCfg, workdir: Path, out: Path,
           extra: list | None = None) -> Path:
    """extra: zusätzliche ISO-Spuren (config.ExtraIso); deren Ton wird mit „mix“ in den Clip gemischt."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    args, _ = build_command(recipe, sources, cfg, workdir, tmp, extra=extra)
    media.run(args, timeout=900, cwd=workdir)
    tmp.replace(out)
    return out


def thumbnail(video: Path, out: Path, at: float = 1.0) -> Path:
    media.run([media.FFMPEG, "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
               "-vf", "scale=360:-2", "-q:v", "4", str(out)])
    return out


def preview_layout(layout: Layout) -> str:
    return {"split": "Facecam oben, Game unten", "facecam": "Nur Facecam", "game": "Nur Game"}[layout.value]
