"""Automatische Prüfung eines fertigen Clips, bevor er ins Review geht."""
from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path

from .. import media


def _filter_log(path: Path, af: str | None = None, vf: str | None = None) -> str:
    cmd = [media.FFMPEG, "-hide_banner", "-nostats", "-i", str(path)]
    if vf:
        cmd += ["-vf", vf, "-an"]
    if af:
        cmd += ["-af", af, "-vn"]
    cmd += ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600).stderr


def black_seconds(path: Path) -> float:
    log = _filter_log(path, vf="blackdetect=d=0.3:pix_th=0.10")
    return sum(float(d) for d in re.findall(r"black_duration:([\d.]+)", log))


def silence_seconds(path: Path) -> float:
    log = _filter_log(path, af="silencedetect=n=-45dB:d=1.5")
    return sum(float(d) for d in re.findall(r"silence_duration: ([\d.]+)", log))


def loudness(path: Path) -> float | None:
    log = _filter_log(path, af="loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", log, re.S)
    if not m:
        return None
    try:
        return float(json.loads(m.group(0))["input_i"])
    except (ValueError, KeyError):
        return None


def check(path: Path, expected_duration: float, max_seconds: float, width: int, height: int) -> dict:
    """Ergebnis mit `ok`, `issues` (blockierend) und `warnings` (Hinweise im Review)."""
    issues: list[str] = []
    warnings: list[str] = []
    dur = media.duration(path)
    try:
        w, h = media.video_size(path)
    except media.MediaError:
        w = h = 0
    if (w, h) != (width, height):
        issues.append(f"Auflösung {w}×{h} statt {width}×{height}")
    if dur <= 1:
        issues.append("Datei leer oder unlesbar")
    elif dur > max_seconds + 0.5:
        issues.append(f"{dur:.1f} s ist länger als {max_seconds:.0f} s")
    elif abs(dur - expected_duration) > 1.0:
        warnings.append(f"Länge {dur:.1f} s weicht vom Rezept ({expected_duration:.1f} s) ab")
    black = black_seconds(path) if dur > 1 else 0.0
    if black > 1.0:
        issues.append(f"{black:.1f} s Schwarzbild")
    elif black > 0:
        warnings.append(f"{black:.1f} s Schwarzbild")
    silence = silence_seconds(path) if dur > 1 else 0.0
    if silence > dur * 0.4 and dur > 1:
        issues.append(f"{silence:.1f} s Stille")
    elif silence > 3:
        warnings.append(f"{silence:.1f} s Stille")
    lufs = loudness(path) if dur > 1 else None
    if lufs is not None and abs(lufs + 14) > 2.5:
        warnings.append(f"Lautheit {lufs:.1f} LUFS (Ziel −14)")
    return {"ok": not issues, "issues": issues, "warnings": warnings, "duration": round(dur, 2),
            "black_s": round(black, 2), "silence_s": round(silence, 2), "lufs": lufs}


def frames_b64(path: Path, workdir: Path, count: int = 3) -> list[str]:
    dur = media.duration(path)
    out = []
    for i in range(count):
        at = dur * (i + 0.5) / count
        f = workdir / f"qa_{i}.jpg"
        media.run([media.FFMPEG, "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(path), "-frames:v", "1",
                   "-vf", "scale=540:-2", "-q:v", "5", str(f)])
        out.append(base64.b64encode(f.read_bytes()).decode())
    return out


VISION_PROMPT = """Das sind drei Standbilder aus einem Hochkant-Clip für TikTok/Reels/Shorts.
Prüfe nur diese Punkte und antworte mit "ok" (true/false) und einer Liste "hinweise":
- Sind private Daten lesbar (E-Mail, Adressen, Passwörter, Discord-DMs, Telefonnummern)?
- Ist das Bild kaputt (Schwarzbild, eingefroren, Kamera aus, falscher Ausschnitt, Gesicht abgeschnitten)?
- Verdecken die Untertitel etwas Wichtiges?
ok=false nur bei echten Problemen."""


VISION_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "hinweise": {"type": "array", "items": {"type": "string"}}},
    "required": ["ok", "hinweise"],
    "additionalProperties": False,
}


def vision_check(client, model: str, path: Path, workdir: Path, on_usage=None, effort: str = "low") -> dict:
    from ..highlights.claude import answer_text

    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}}
               for b in frames_b64(path, workdir)]
    content.append({"type": "text", "text": VISION_PROMPT})
    # Nachdenken zählt gegen max_tokens; 400 reichten dafür nicht und die Prüfung lief ins Leere.
    msg = client.messages.create(model=model, max_tokens=8000, messages=[{"role": "user", "content": content}],
                                 output_config={"effort": effort,
                                                "format": {"type": "json_schema", "schema": VISION_SCHEMA}})
    if on_usage and getattr(msg, "usage", None):
        on_usage(model, msg.usage)
    data = json.loads(answer_text(msg))
    return {"ok": bool(data.get("ok", True)), "hinweise": [str(h) for h in data.get("hinweise", [])]}
