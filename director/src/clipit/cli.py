"""Kommandozeile: `clipit serve`, `clipit doctor`, `clipit render`, `clipit archive`, …"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
from pathlib import Path

from . import config as config_mod
from . import media


def cmd_serve(cfg, args) -> None:
    import uvicorn

    from .api.app import create_app

    uvicorn.run(create_app(cfg), host=cfg.server.host, port=cfg.server.port, log_level="info")


def cmd_doctor(cfg, args) -> int:
    """Prüft die Umgebung und gibt eine Checkliste aus."""
    import httpx

    ok = True

    def line(good: bool, text: str, hint: str = "") -> None:
        nonlocal ok
        ok &= good
        print(f"{'✔' if good else '✘'} {text}" + (f"\n    → {hint}" if hint and not good else ""))

    line(shutil.which(media.FFMPEG) is not None, f"FFmpeg installiert ({media.FFMPEG})", "brew install ffmpeg-full")
    line(media.has_filter("ass"), "FFmpeg mit Untertitel-Filter (libass)", "brew install ffmpeg-full")
    line(media.has_encoder(cfg.render.video_codec), f"Encoder {cfg.render.video_codec}", "ffmpeg ohne VideoToolbox? brew reinstall ffmpeg")
    try:
        r = httpx.get(cfg.mediamtx.api.rstrip("/") + "/v3/paths/list", timeout=2)
        line(r.status_code == 200, "MediaMTX-API erreichbar")
    except httpx.HTTPError:
        # Nicht „brew services start mediamtx“: das startet ein zweites MediaMTX mit Homebrew-Konfiguration,
        # das Port 1935 belegt und nichts nach ~/ClipIt/recordings aufnimmt.
        line(False, "MediaMTX-API erreichbar",
             'launchctl kickstart -k "gui/$UID/de.uemedia.mediamtx" · Fehler in ~/ClipIt/logs/mediamtx.log · '
             "läuft „brew services“-MediaMTX? → brew services stop mediamtx")
    rec = cfg.paths.path("recordings")
    line(rec.exists(), f"Aufnahmeordner {rec}", "clipit doctor legt ihn mit --fix an")
    if getattr(args, "fix", False):
        cfg.ensure_dirs()
    free = shutil.disk_usage(rec if rec.exists() else Path.home()).free / 1e9
    line(free > 60, f"Freier Speicher {free:.0f} GB (≥ 60 GB empfohlen, ~30 GB pro Streamstunde)")
    line(cfg.paths.path("archive").exists(), f"NAS-Archiv {cfg.paths.path('archive')}", "SMB-Freigabe einhängen (docs/04-mac-mini.md)")
    for key in ("ANTHROPIC_API_KEY", "TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "TWITCH_REFRESH_TOKEN", "OBS_WEBSOCKET_PASSWORD"):
        line(bool(config_mod.secret(key)), f"{key} gesetzt", "in ~/ClipIt/.env eintragen")
    try:
        if cfg.transcribe.backend == "mlx":
            import mlx_whisper  # noqa: F401
        elif cfg.transcribe.backend == "faster":
            import faster_whisper  # noqa: F401
        line(True, f"Whisper-Backend {cfg.transcribe.backend}")
    except ImportError:
        line(False, f"Whisper-Backend {cfg.transcribe.backend}", "pip install 'clipit[mlx]'")
    fonts = Path(__file__).parent / "assets" / "fonts"
    line(any(fonts.glob("*.ttf")), "Untertitel-Schrift Space Grotesk", "scripts/fetch-fonts.sh")
    print("\nAlles bereit." if ok else "\nBitte die markierten Punkte erledigen.")
    return 0 if ok else 1


def cmd_sync_clip(cfg, args) -> None:
    from .ingest.sync import make_sync_clip

    out = Path(args.out).expanduser()
    make_sync_clip(out)
    print(f"Sync-Clip geschrieben: {out}\nIn OBS als Medienquelle „{cfg.obs.sync_media_source}“ in allen ISO-Szenen einbinden.")


def _director(cfg):
    from .worker import Director

    return Director(cfg)


def cmd_render(cfg, args) -> None:
    import asyncio

    d = _director(cfg)
    r = d.db.clip(args.clip)
    if not r:
        sys.exit(f"Clip {args.clip} unbekannt")
    asyncio.run(d.render_clip(r))
    r = d.db.clip(args.clip)
    print(json.dumps({"status": r.status.value, "output": r.output, "qa": r.qa}, indent=2, ensure_ascii=False))


def cmd_archive(cfg, args) -> None:
    from .archive import archive_stream
    from .db import DB

    db = DB(cfg.paths.path("db"))
    print(archive_stream(db, cfg, args.stream, force=args.force))


def cmd_final(cfg, args) -> None:
    import asyncio

    d = _director(cfg)

    async def run() -> None:
        task = asyncio.create_task(d.render_loop())
        await d.final_pass(args.stream)
        while d.render_q.qsize():
            await asyncio.sleep(2)
        task.cancel()

    asyncio.run(run())


def cmd_ingest(cfg, args) -> None:
    """Liest vorhandene Segmente ein (z. B. nach einem Neustart oder für Tests mit Aufnahmen)."""
    d = _director(cfg)
    print(f"{d.scan_once(stale=0)} Segmente aufgenommen")


def cmd_resolve(cfg, args) -> None:
    from .resolve import open_in_resolve
    from .resolve.export import export

    d = _director(cfg)
    r = d.db.clip(args.clip)
    if not r:
        sys.exit(f"Clip {args.clip} unbekannt")
    manifest = export(r, d.sources(r.stream_id, r.span()), cfg.render, cfg.paths.path("work") / r.stream_id / r.id / "resolve")
    print(json.dumps(open_in_resolve(manifest, cfg.resolve, args.render), ensure_ascii=False))


def cmd_demo(cfg, args) -> None:
    """Legt eine Demo-Umgebung an und startet das Dashboard darauf."""
    from .demo import build

    base = Path(args.dir).expanduser()
    cfg.paths.recordings, cfg.paths.work = str(base / "recordings"), str(base / "work")
    cfg.paths.clips, cfg.paths.ready = str(base / "clips"), str(base / "ready")
    cfg.paths.archive, cfg.paths.db = str(base / "nas"), str(base / "clipit.db")
    cfg.transcribe.backend = "none"
    cfg.claude.vision_qa = False
    cfg.server.pin = ""
    if not media.has_encoder(cfg.render.video_codec):
        cfg.render.video_codec = "libx264"
    cfg.ensure_dirs()
    if not cfg.paths.path("db").exists():
        build(cfg)
    if not args.no_serve:
        cmd_serve(cfg, args)


def cmd_obs_scenes(cfg, args) -> None:
    """Schreibt OBS-Szenensammlung und -Profil mit Mac-IP und MediaMTX-Passwort."""
    from .obs_export import write

    w, h = (2560, 1440) if args.canvas == "1440" else (1920, 1080)
    files = write(Path(args.out).expanduser(), args.mac or cfg.server.public_host, args.password, (w, h), args.sync_file,
                  args.platform, cfg.tracks.extra, args.iso_only, args.codec,
                  [r for r, c in cfg.tracks.core.items() if c.audio_only])
    print("\n".join(str(f) for f in files))
    print("\nOBS: Szenensammlung → Importieren (JSON) · Profil → Importieren (Ordner). Anleitung: docs/03-obs.md")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="clipit", description="Automatische Clips aus dem eigenen Twitch-Stream")
    p.add_argument("-c", "--config", help="Pfad zur clipit.toml (Standard: ~/ClipIt/clipit.toml)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="Director und Dashboard starten")
    d = sub.add_parser("doctor", help="Umgebung prüfen")
    d.add_argument("--fix", action="store_true", help="fehlende Ordner anlegen")
    s = sub.add_parser("sync-clip", help="Sync-Medienquelle (Blitz + Piepton) für OBS erzeugen")
    s.add_argument("out", nargs="?", default="~/ClipIt/clipit-sync.mp4")
    r = sub.add_parser("render", help="Einen Clip neu rendern")
    r.add_argument("clip")
    a = sub.add_parser("archive", help="Stream aufs NAS archivieren")
    a.add_argument("stream")
    a.add_argument("--force", action="store_true", help="auch mit offenen Clips")
    f = sub.add_parser("final", help="Endabgleich für einen Stream erneut ausführen")
    f.add_argument("stream")
    sub.add_parser("ingest", help="Vorhandene Segmente einlesen")
    rv = sub.add_parser("resolve", help="Clip als Timeline in DaVinci Resolve öffnen")
    rv.add_argument("clip")
    rv.add_argument("--render", action="store_true")
    ob = sub.add_parser("obs-scenes", help="OBS-Szenensammlung und -Profil zum Importieren erzeugen")
    ob.add_argument("--mac", help="IP des Mac Mini (Standard: server.public_host)")
    ob.add_argument("--password", required=True, help="Passwort des Benutzers clipit aus mediamtx.yml")
    ob.add_argument("--canvas", choices=["1080", "1440"], default="1080", help="Basis-Auflösung in OBS")
    ob.add_argument("--sync-file", default="C:/ClipIt/clipit-sync.mp4", help="Pfad zum Sync-Clip auf dem Streaming-PC")
    ob.add_argument("--out", default="~/ClipIt/obs")
    ob.add_argument("--platform", choices=["windows", "mac"], default="windows", help="Betriebssystem des Streaming-PC")
    ob.add_argument("--codec", choices=["h264", "hevc"], default="h264", help="ISO-Encoder (hevc nur auf dem Mac)")
    ob.add_argument("--iso-only", action="store_true", help="nur die ISO-Szenen (inkl. zusätzlicher ISOs)")
    dm = sub.add_parser("demo", help="Demo mit synthetischem Stream starten (ohne OBS)")
    dm.add_argument("--dir", default="~/ClipIt-Demo")
    dm.add_argument("--no-serve", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config_mod.load(args.config)
    handlers = {"serve": cmd_serve, "doctor": cmd_doctor, "sync-clip": cmd_sync_clip, "render": cmd_render,
                "archive": cmd_archive, "final": cmd_final, "ingest": cmd_ingest, "resolve": cmd_resolve, "demo": cmd_demo, "obs-scenes": cmd_obs_scenes}
    rc = handlers[args.cmd](cfg, args)
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()
