"""DaVinci-Resolve-Anbindung auf Abruf: direkt per Skript-API oder über einen Claude-Agenten mit Resolve-MCP."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from ..config import ResolveCfg

SCRIPT = Path(__file__).with_name("build_timeline.py")


class ResolveError(RuntimeError):
    pass


def open_in_resolve(manifest: Path, cfg: ResolveCfg, render_after: bool = False) -> dict:
    if cfg.mode == "agent":
        from .agent import build_with_agent

        return build_with_agent(manifest, cfg, render_after)
    cmd = [sys.executable, str(SCRIPT), str(manifest)] + (["--render"] if render_after else [])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800,
                          env={**__import__("os").environ, "CLIPIT_RESOLVE_PROJECT": cfg.project_prefix})
    if proc.returncode != 0:
        raise ResolveError(proc.stderr.strip()[-800:] or "Resolve-Skript fehlgeschlagen")
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    return json.loads(lines[-1]) if lines else {}
