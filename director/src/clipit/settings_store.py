"""Einstellungen aus dem Dashboard in die Dateien auf dem Mac Mini schreiben.

- clipit.toml   alle Einstellungen (vorher Sicherungskopie clipit.toml.bak)
- .env          Zugangsdaten; werden nie ans Dashboard zurückgegeben, nur „gesetzt ja/nein“
- mediamtx.yml  Passwort des Benutzers clipit für den Empfang aus OBS
Danach startet ClipIt sich selbst neu (launchd startet den Dienst sofort wieder).
"""
from __future__ import annotations

import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import tomli_w

from . import config as config_mod
from .config import Settings

SECRETS = {
    "ANTHROPIC_API_KEY": "Anthropic-API-Key",
    "TWITCH_CLIENT_ID": "Twitch Client-ID",
    "TWITCH_CLIENT_SECRET": "Twitch Client-Secret",
    "TWITCH_REFRESH_TOKEN": "Twitch Refresh-Token",
    "OBS_WEBSOCKET_PASSWORD": "OBS-WebSocket-Passwort",
}
HEADER = ("# ClipIt-Einstellungen – werden vom Dashboard (Setup) geschrieben.\n"
          "# Erklärungen zu allen Werten: config/clipit.example.toml im Repo.\n\n")
# Passwort optional in Anführungszeichen. Geschrieben wird es immer mit: MediaMTX ≥ 1.22 lehnt die ganze
# Konfiguration ab, wenn YAML ein Passwort als Zahl liest (z. B. 123456, 1e5, 0x1f).
MTX_RE = re.compile(r"(-\s*user:\s*clipit\s*\n\s*pass:\s*)(\"[^\"\n]*\"|\S*)")


def config_path() -> Path:
    return config_mod.current_path()


def env_path() -> Path:
    return config_path().parent / ".env"


def mediamtx_path() -> Path:
    return config_path().parent / "mediamtx.yml"


def secrets_state() -> dict[str, dict]:
    values = read_env(env_path())
    out = {}
    for key, label in SECRETS.items():
        v = values.get(key) or os.environ.get(key, "")
        out[key] = {"label": label, "set": bool(v), "hint": f"…{v[-4:]}" if len(v) > 8 else ""}
    return out


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def write_env(path: Path, updates: dict[str, str | None]) -> None:
    """Setzt oder löscht Schlüssel (None = löschen), Kommentare und übrige Zeilen bleiben erhalten."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done: set[str] = set()
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.strip().startswith("#") else None
        if key in updates:
            done.add(key)
            if updates[key] is None:
                continue
            out.append(f"{key}={updates[key]}")
        else:
            out.append(line)
    for key, value in updates.items():
        if key not in done and value is not None:
            out.append(f"{key}={value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    for key, value in updates.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def mediamtx_password() -> str:
    p = mediamtx_path()
    if not p.exists():
        return ""
    m = MTX_RE.search(p.read_text(encoding="utf-8"))
    return m.group(2).strip('"') if m else ""


def set_mediamtx_password(password: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9._~-]{6,64}", password):
        raise ValueError("Empfangs-Passwort: 6–64 Zeichen, nur Buchstaben, Ziffern und . _ ~ - (es steht in einer URL)")
    p = mediamtx_path()
    if not p.exists():
        raise ValueError(f"{p} fehlt – erst scripts/install-macmini.sh ausführen")
    text = p.read_text(encoding="utf-8")
    if not MTX_RE.search(text):
        raise ValueError("Benutzer „clipit“ in mediamtx.yml nicht gefunden")
    shutil.copy2(p, p.with_name("mediamtx.yml.bak"))
    p.write_text(MTX_RE.sub(lambda m: f'{m.group(1)}"{password}"', text, count=1), encoding="utf-8")
    return True


MTX_IPS_RE = re.compile(r"(-\s*user:\s*clipit\s*\n\s*pass:\s*\S*[^\n]*\n\s*ips:\s*)(\[[^\]]*\])")
PRIVATE_NETS = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]


def sender_ips(obs) -> list[str]:
    """Wer darf Spuren an MediaMTX schicken: nur der Streaming-PC oder alle privaten Netze."""
    if obs.restrict_sender:
        try:
            ip = ipaddress.ip_address(obs.host)
        except ValueError:
            raise ValueError("„Nur dieser PC darf senden“ braucht eine IP-Adresse, keinen Rechnernamen")
        return [f"{ip}/{32 if ip.version == 4 else 128}"]
    return PRIVATE_NETS


def sync_mediamtx_sender(obs) -> bool:
    """Schreibt die erlaubten Absender in mediamtx.yml. True, wenn sich etwas geändert hat."""
    p = mediamtx_path()
    if not p.exists():
        return False
    text = p.read_text(encoding="utf-8")
    m = MTX_IPS_RE.search(text)
    if not m:
        return False
    new = "[" + ", ".join(f'"{x}"' for x in sender_ips(obs)) + "]"
    if m.group(2).replace("'", '"').replace(" ", "") == new.replace(" ", ""):
        return False
    shutil.copy2(p, p.with_name("mediamtx.yml.bak"))
    p.write_text(text[:m.start(2)] + new + text[m.end(2):], encoding="utf-8")
    return True


MTX_PATHS_RE = re.compile(r"(?ms)^paths:[^\n]*\n(?:(?:[ \t]+[^\n]*|[ \t]*)\n?)*")


def sync_mediamtx_paths(tracks) -> bool:
    """Schreibt alle ISO-Spuren (feste und zusätzliche) als Pfade in mediamtx.yml. True bei Änderung."""
    p = mediamtx_path()
    if not p.exists():
        return False
    text = p.read_text(encoding="utf-8")
    block = "paths:\n" + "".join(f"  {path}:\n" for path in tracks.all().values())
    m = MTX_PATHS_RE.search(text)
    new = (text[:m.start()] + block + text[m.end():]) if m else text.rstrip("\n") + "\n\n" + block
    if new == text:
        return False
    shutil.copy2(p, p.with_name("mediamtx.yml.bak"))
    p.write_text(new, encoding="utf-8")
    return True


def local_ip() -> str:
    """IP des Mac Mini im LAN (ohne Datenverkehr ermittelt)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


async def discover_obs(port: int = 4455, timeout: float = 0.6) -> list[dict]:
    """Sucht im eigenen /24-Netz nach Rechnern, auf denen obs-websocket lauscht."""
    import asyncio

    me = local_ip()
    if me.startswith("127."):
        return []
    net = ipaddress.ip_network(f"{me}/24", strict=False)
    sem = asyncio.Semaphore(64)

    async def probe(ip: str):
        async with sem:
            try:
                _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
                w.close()
                name = ""
                try:
                    name = (await asyncio.to_thread(socket.gethostbyaddr, ip))[0]
                except OSError:
                    pass
                return {"ip": ip, "name": name}
            except (OSError, asyncio.TimeoutError):
                return None

    found = await asyncio.gather(*(probe(str(h)) for h in net.hosts() if str(h) != me))
    return [f for f in found if f]


def save_config(data: dict) -> Settings:
    """Prüft die Werte (wirft bei Fehlern) und schreibt clipit.toml."""
    cfg = Settings.model_validate(data)
    p = config_path()
    if p.exists():
        shutil.copy2(p, p.with_name("clipit.toml.bak"))
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(HEADER + tomli_w.dumps(cfg.model_dump(mode="json")), encoding="utf-8")
    tmp.replace(p)
    return cfg


def restart_mediamtx() -> str:
    if sys.platform != "darwin":
        return "MediaMTX bitte von Hand neu starten"
    r = subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/de.uemedia.mediamtx"],
                       capture_output=True, text=True)
    return "MediaMTX neu gestartet" if r.returncode == 0 else f"MediaMTX-Neustart fehlgeschlagen: {r.stderr.strip()}"


def restart_self(delay: float = 1.0) -> None:
    """Ersetzt den laufenden Prozess durch einen frischen (gleiche Argumente, neue Einstellungen)."""
    time.sleep(delay)
    os.execv(sys.executable, [sys.executable, *sys.argv])
