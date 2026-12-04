"""Verbindungs-Checks: einmal als Test-Knopf im Setup, einmal als Dauer-Überwachung für die Status-Leiste.

Status je Verbindung:
  ok     grün   alles in Ordnung
  warn   gelb   läuft, aber mit Hinweis (z. B. wenig Speicher, Modell nicht gefunden)
  error  rot    eingerichtet, aber nicht erreichbar oder abgelehnt
  off    grau   nicht eingerichtet oder gerade nicht nötig (z. B. kein Stream, Resolve geschlossen)
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Callable
from urllib.parse import urlsplit

import httpx

from .config import Settings
from .config import secret as saved_secret


class Off(Exception):
    """Nicht eingerichtet bzw. gerade nicht nötig (grau)."""


class Warn(Exception):
    """Funktioniert, aber mit Hinweis (gelb)."""


@dataclass
class Check:
    key: str
    label: str
    icon: str
    section: str                  # Ziel in Setup (#settings-<section>)
    interval_s: float             # wie oft im Hintergrund prüfen
    state: str = "off"
    text: str = "noch nicht geprüft"
    checked: float = 0.0
    meta: dict = field(default_factory=dict)


CHECKS: list[Check] = [
    Check("obs", "Streaming-PC (OBS)", "desktop_windows", "obs", 30),
    Check("mediamtx", "Empfang", "settings_input_antenna", "empfang", 15),
    Check("inputs", "ISO-Spuren", "video_camera_front", "empfang", 10),
    Check("twitch", "Twitch", "live_tv", "twitch", 600),
    Check("claude", "Claude", "auto_awesome", "claude", 1800),
    Check("whisper", "Whisper", "subtitles", "transkript", 3600),
    Check("archive", "Archiv (NAS)", "dns", "ordner", 120),
    Check("disk", "SSD", "hard_drive", "ordner", 60),
    Check("ntfy", "Push", "notifications", "push", 900),
    Check("resolve", "Resolve", "video_settings", "resolve", 60),
]


async def check(what: str, cfg: Settings, secret: Callable[[str], str] = saved_secret, director=None) -> str:
    """Führt einen Check aus. Rückgabe = Text für „ok“; Off/Warn/sonstige Ausnahmen bestimmen den Status."""
    if what == "claude":
        key = secret("ANTHROPIC_API_KEY")
        if not key:
            raise Off("Kein API-Key eingetragen")
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get("https://api.anthropic.com/v1/models", params={"limit": 100},
                            headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        if r.status_code == 401:
            raise ValueError("API-Key ungültig")
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", [])]
        missing = [m for m in (cfg.claude.model_live, cfg.claude.model_final) if ids and m not in ids]
        if missing:
            raise Warn(f"Verbunden, aber Modell nicht verfügbar: {', '.join(missing)}")
        return f"Verbunden · {cfg.claude.model_live} / {cfg.claude.model_final}"

    if what == "twitch":
        from .signals.twitch import Twitch

        if director is not None and getattr(director, "twitch", None) and not any(
                secret(k) != saved_secret(k) for k in ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "TWITCH_REFRESH_TOKEN")):
            tw = director.twitch
        else:
            tw = Twitch(cfg.twitch.broadcaster_login)
            tw.client_id, tw.client_secret, tw.refresh_token = (
                secret("TWITCH_CLIENT_ID"), secret("TWITCH_CLIENT_SECRET"), secret("TWITCH_REFRESH_TOKEN"))
        if not tw.configured:
            raise Off("Kanal oder Zugangsdaten fehlen")
        await tw.refresh()
        await tw.init()
        live = await tw.stream_started()
        return f"Angemeldet als {cfg.twitch.broadcaster_login}" + (" · LIVE" if live else " · offline")

    if what == "obs":
        if not cfg.obs.host:
            raise Off("IP des Streaming-PC eintragen")
        if director is not None and getattr(director, "obs", None) and director.obs.connected \
                and secret("OBS_WEBSOCKET_PASSWORD") == saved_secret("OBS_WEBSOCKET_PASSWORD"):
            return f"Verbunden mit {urlsplit(cfg.obs.ws_url).hostname}"
        import websockets

        try:
            ws_cm = websockets.connect(cfg.obs.ws_url, open_timeout=4)
            async with ws_cm as ws:
                hello = json.loads(await asyncio.wait_for(ws.recv(), 4))["d"]
                ident: dict = {"rpcVersion": 1}
                if "authentication" in hello:
                    a = hello["authentication"]
                    pw = secret("OBS_WEBSOCKET_PASSWORD")
                    if not pw:
                        raise ValueError("OBS verlangt ein Passwort, im Setup ist keins eingetragen")
                    s1 = base64.b64encode(hashlib.sha256((pw + a["salt"]).encode()).digest()).decode()
                    ident["authentication"] = base64.b64encode(hashlib.sha256((s1 + a["challenge"]).encode()).digest()).decode()
                await ws.send(json.dumps({"op": 1, "d": ident}))
                try:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), 4))
                except Exception:  # noqa: BLE001 – OBS schließt bei falschem Passwort die Verbindung
                    msg = {}
                if msg.get("op") != 2:
                    raise ValueError("Anmeldung abgelehnt – WebSocket-Passwort prüfen")
                return f"Verbunden mit {urlsplit(cfg.obs.ws_url).hostname} (obs-websocket {hello.get('obsWebSocketVersion', '?')})"
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001 – Netzwerk, Zeitüberschreitung, WebSocket-Handshake
            raise ValueError(f"{urlsplit(cfg.obs.ws_url).hostname} nicht erreichbar – PC an, OBS offen, "
                             f"WebSocket-Server aktiv? ({e.__class__.__name__})")

    if what in ("mediamtx", "inputs"):
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                items = (await c.get(cfg.mediamtx.api.rstrip("/") + "/v3/paths/list")).json().get("items", [])
        except httpx.HTTPError:
            if what == "inputs":
                raise Off("Wartet auf den Empfang")
            raise ValueError("MediaMTX läuft nicht – launchctl kickstart -k gui/$UID/de.uemedia.mediamtx")
        ready = {i["name"] for i in items if i.get("ready")}
        if what == "mediamtx":
            return "Läuft, wartet auf OBS" if not ready else f"Läuft · {len(ready)} Eingänge aktiv"
        wanted = list(cfg.tracks.all().values())
        have = [t for t in wanted if t in ready]
        live = director is not None and director.sid() is not None
        if not have:
            if live:
                raise ValueError("Stream läuft, aber keine ISO-Spur kommt an – Source Record in OBS prüfen")
            raise Off("Kein Stream – Spuren kommen, sobald OBS streamt")
        if len(have) < len(wanted):
            missing = [t for t in wanted if t not in ready]
            raise Warn(f"{len(have)}/{len(wanted)} Spuren · fehlt: {', '.join(missing)}")
        return f"Alle {len(wanted)} Spuren kommen an"

    if what == "archive":
        root = cfg.paths.path("archive")
        if not str(cfg.paths.archive).strip():
            raise Off("Kein Archivpfad eingetragen")
        if not root.exists():
            raise ValueError(f"{root} nicht gefunden – NAS-Freigabe eingehängt?")
        probe = root / ".clipit-test"
        probe.write_text("ok")
        probe.unlink()
        free = shutil.disk_usage(root).free / 1e12
        if free < 0.2:
            raise Warn(f"Erreichbar, aber nur {free * 1000:.0f} GB frei")
        return f"Erreichbar · {free:.1f} TB frei"

    if what == "disk":
        rec = cfg.paths.path("recordings")
        free = shutil.disk_usage(rec if rec.exists() else rec.parent if rec.parent.exists() else "/").free / 1e9
        hours = free / 30
        if free < 20:
            raise ValueError(f"Nur {free:.0f} GB frei – Streams archivieren!")
        if free < 60:
            raise Warn(f"{free:.0f} GB frei (≈ {hours:.0f} h Aufnahme)")
        return f"{free:.0f} GB frei (≈ {hours:.0f} h Aufnahme)"

    if what == "ntfy":
        url = cfg.notify.ntfy_url.strip()
        if not url:
            raise Off("Keine ntfy-Adresse eingetragen")
        parts = urlsplit(url)
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get(f"{parts.scheme}://{parts.netloc}/v1/health")
        if r.status_code >= 400:
            raise ValueError(f"ntfy-Server antwortet mit {r.status_code}")
        return f"Server {parts.netloc} erreichbar"

    if what == "ntfy-send":
        if not cfg.notify.ntfy_url:
            raise Off("Keine ntfy-Adresse eingetragen")
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.post(cfg.notify.ntfy_url, content="Test aus dem ClipIt-Dashboard".encode(),
                             headers={"Title": "ClipIt", "Tags": "clapper"})
        r.raise_for_status()
        return "Testnachricht gesendet – kommt sie aufs Handy?"

    if what == "whisper":
        backend = cfg.transcribe.backend
        mod = {"mlx": "mlx_whisper", "faster": "faster_whisper"}.get(backend)
        if mod is None:
            raise Off(f"Backend „{backend}“ – keine Transkription")
        import importlib.util

        if importlib.util.find_spec(mod) is None:
            raise ValueError(f"{mod} nicht installiert – pip install 'clipit[{backend}]'")
        lag = None
        if director is not None and director.sid():
            lw = director.db.last_word_time(director.sid())
            lag = time.time() - lw if lw else None
        if lag is not None and lag > 45:
            raise Warn(f"Transkript hängt {lag:.0f} s hinterher – kleineres Live-Modell wählen")
        return f"{backend} · {cfg.transcribe.live_model.split('/')[-1]}" + (f" · {lag:.0f} s Verzögerung" if lag else "")

    if what == "resolve":
        if cfg.resolve.mode == "agent" and not cfg.resolve.mcp_command:
            raise ValueError("Agent-Modus ohne MCP-Startbefehl")
        if sys.platform != "darwin":
            raise Off("Nur auf dem Mac prüfbar")
        running = subprocess.run(["pgrep", "-x", "Resolve"], capture_output=True).returncode == 0
        if not running:
            raise Off("Nicht gestartet – wird nur für „In Resolve öffnen“ gebraucht")
        return "Läuft"

    raise ValueError(f"Unbekannter Check: {what}")


async def run_one(c: Check, cfg: Settings, director=None, secret: Callable[[str], str] = saved_secret) -> Check:
    try:
        c.text, c.state = await asyncio.wait_for(check(c.key, cfg, secret, director), 20), "ok"
    except Off as e:
        c.state, c.text = "off", str(e)
    except Warn as e:
        c.state, c.text = "warn", str(e)
    except asyncio.TimeoutError:
        c.state, c.text = "error", "Keine Antwort (Zeitüberschreitung)"
    except Exception as e:  # noqa: BLE001
        msg = str(e) or e.__class__.__name__
        c.state, c.text = "error", msg if isinstance(e, ValueError) else f"{e.__class__.__name__}: {msg}"
    c.checked = time.time()
    return c


class Monitor:
    """Prüft alle Verbindungen in ihrem eigenen Rhythmus und hält den letzten Stand bereit."""

    def __init__(self, cfg: Settings, director=None):
        self.cfg = cfg
        self.director = director
        self.checks = {c.key: Check(**{**asdict(c), "meta": {}}) for c in CHECKS}

    def snapshot(self) -> list[dict]:
        return [asdict(c) for c in self.checks.values()]

    async def refresh(self, keys: list[str] | None = None) -> list[dict]:
        todo = [self.checks[k] for k in (keys or self.checks) if k in self.checks]
        await asyncio.gather(*(run_one(c, self.cfg, self.director) for c in todo))
        return self.snapshot()

    async def run(self, stop: asyncio.Event) -> None:
        await asyncio.sleep(3)  # OBS-/Twitch-Schleifen erst verbinden lassen
        while not stop.is_set():
            now = time.time()
            due = [k for k, c in self.checks.items() if now - c.checked >= c.interval_s]
            if due:
                await self.refresh(due)
            await asyncio.sleep(5)
