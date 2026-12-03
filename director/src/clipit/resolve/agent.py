"""Agent-Modus: Ein Claude-Agent baut die Timeline über den DaVinci-Resolve-MCP.

Sinnvoll, wenn mehr als das Standard-Layout gewünscht ist (z. B. „mach den Hook mit Zoom“).
Voraussetzung: `pip install 'clipit[agent]'` und in clipit.toml unter [resolve] `mcp_command`,
z. B. der Startbefehl des Resolve-MCP-Servers. Der Agent bekommt das Manifest und das
Referenzskript build_timeline.py als Vorlage.
"""
from __future__ import annotations

import asyncio
import json
import shlex
from pathlib import Path

from ..config import ResolveCfg, secret

PROMPT = """Baue in DaVinci Resolve eine 9:16-Timeline für einen Kurzclip.
Manifest (alle Pfade, Abschnitte, Zuschnitte): {manifest}
Referenz-Implementierung, die genau das tut: {script}
Nutze die Resolve-Werkzeuge des MCP (z. B. run_script mit dem Inhalt der Referenz und dem Manifest-Pfad).
Projektname: {project}. {extra}
Antworte am Ende nur mit JSON: {{"timeline": "...", "ok": true}}"""


def build_with_agent(manifest: Path, cfg: ResolveCfg, render_after: bool = False, extra: str = "") -> dict:
    from claude_agent_sdk import ClaudeAgentOptions, query  # type: ignore

    if not cfg.mcp_command:
        raise RuntimeError("[resolve] mcp_command ist leer")
    parts = shlex.split(cfg.mcp_command)
    opts = ClaudeAgentOptions(
        mcp_servers={"resolve": {"command": parts[0], "args": parts[1:]}},
        allowed_tools=["mcp__resolve__*"],
        env={"ANTHROPIC_API_KEY": secret("ANTHROPIC_API_KEY")},
        max_turns=20,
    )
    prompt = PROMPT.format(manifest=manifest, script=Path(__file__).with_name("build_timeline.py"),
                           project=cfg.project_prefix, extra=extra + (" Danach rendern." if render_after else ""))

    async def run() -> str:
        text = ""
        async for msg in query(prompt=prompt, options=opts):
            for block in getattr(msg, "content", []) or []:
                text += getattr(block, "text", "") or ""
        return text

    out = asyncio.run(run())
    start, end = out.rfind("{"), out.rfind("}")
    return json.loads(out[start:end + 1]) if start >= 0 else {"ok": False, "raw": out[-500:]}
