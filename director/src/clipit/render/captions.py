"""Wortweise animierte Untertitel im TikTok-Stil als ASS-Datei.

Es stehen jeweils bis zu drei Wörter da, das gesprochene Wort leuchtet in der Akzentfarbe
und springt kurz an. Gäste bekommen eine eigene Farbe. Farben aus dem ueLights-Design.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..models import CaptionWord, Range

ACCENT = "#b794ff"         # Violett, aktives Wort (Streamer)
GUEST_ACCENTS = ["#3de0e8", "#ffd166", "#7cf29c"]  # Cyan, Gelb, Grün für Gäste
TEXT = "#ffffff"
OUTLINE = "#07060b"

FONTS_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
BUNDLED_FONTS = ["Space Grotesk"]   # liegt in assets/fonts, funktioniert immer
# Gut lesbare, kräftige Schriften, die macOS mitbringt. Angeboten wird nur, was fontconfig (libass) findet.
SYSTEM_FONTS = ["Arial Black", "Impact", "Montserrat", "Avenir Next Condensed", "Avenir Next", "Futura",
                "DIN Condensed", "DIN Alternate", "Helvetica Neue", "Arial Rounded MT Bold", "Gill Sans",
                "Trebuchet MS", "Verdana", "Rockwell", "Copperplate", "Marker Felt", "Chalkboard SE"]


def _usable(family: str) -> bool:
    """Ist die Schrift installiert und in fetter, aufrechter Form vorhanden? (Sonst nimmt libass z. B. bei
    „Montserrat“ die einzig installierte dünne Kursive.)"""
    try:
        out = subprocess.run(["fc-match", "-f", "%{family}|%{slant}", f"{family}:bold"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    fams, _, slant = out.partition("|")
    return family in [f.strip() for f in fams.split(",")] and slant.strip() in ("", "0")


@lru_cache(maxsize=1)
def available_fonts() -> list[str]:
    """Schriften für die Untertitel: mitgelieferte zuerst, dann brauchbare aus SYSTEM_FONTS."""
    if not shutil.which("fc-match"):
        return list(BUNDLED_FONTS)
    return BUNDLED_FONTS + [f for f in SYSTEM_FONTS if _usable(f)]


def ass_color(hex_: str, alpha: int = 0) -> str:
    h = hex_.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


@dataclass
class Placed:
    t0: float          # Zeit im fertigen Clip
    t1: float
    text: str
    speaker: str


def place(words: list[CaptionWord], ranges: list[Range]) -> list[Placed]:
    """Bildet Quellzeiten auf die Clip-Zeitachse ab (Cold Open zuerst, dann Hauptteil)."""
    out: list[Placed] = []
    offset = 0.0
    for r in ranges:
        for w in words:
            if w.t1 <= r.start or w.t0 >= r.end:
                continue
            a = max(w.t0, r.start) - r.start + offset
            b = min(w.t1, r.end) - r.start + offset
            out.append(Placed(a, max(b, a + 0.08), w.text.strip(), w.speaker))
        offset += r.duration
    return dedupe([p for p in out if p.text])


def _key(text: str) -> str:
    return re.sub(r"[^\wäöüß]+", "", text.lower())


def dedupe(words: list[Placed], window: float = 0.8) -> list[Placed]:
    """Zeitlich sortiert und ohne Doppel: Spricht jemand in mehrere ISO-Spuren (Mikrofon, das auch in der
    Gäste-Spur landet), transkribiert Whisper denselben Satz zweimal, leicht versetzt. Ohne das stünden
    beide Fassungen gleichzeitig an derselben Stelle im Bild."""
    out: list[Placed] = []
    for w in sorted(words, key=lambda p: (p.t0, p.t1)):
        k = _key(w.text)
        if k and any(_key(o.text) == k and o.speaker != w.speaker and abs(o.t0 - w.t0) < window for o in out[-8:]):
            continue
        out.append(w)
    return out


def group(words: list[Placed], max_words: int = 3, max_chars: int = 18, gap: float = 0.6) -> list[list[Placed]]:
    groups: list[list[Placed]] = []
    cur: list[Placed] = []
    for w in words:
        too_long = len(" ".join(x.text for x in cur + [w])) > max_chars and cur
        if cur and (len(cur) >= max_words or too_long or w.t0 - cur[-1].t1 > gap or w.speaker != cur[-1].speaker
                    or cur[-1].text.endswith((".", "!", "?"))):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def build_ass(words: list[CaptionWord], ranges: list[Range], width: int, height: int, y: int,
              font: str = "Space Grotesk", size: int = 72, max_chars: int = 18, hook_text: str = "",
              hook_seconds: float = 2.5,
              speaker_colors: bool = True, main_speaker: str = "Tobias") -> str:
    guests: dict[str, str] = {}

    def accent(sp: str) -> str:
        if not speaker_colors or sp == main_speaker:
            return ACCENT
        if sp not in guests:
            guests[sp] = GUEST_ACCENTS[len(guests) % len(GUEST_ACCENTS)]
        return guests[sp]

    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},{ass_color(TEXT)},{ass_color(ACCENT)},{ass_color(OUTLINE)},{ass_color(OUTLINE, 0x60)},1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1
Style: Hook,{font},{int(size * 0.8)},{ass_color(OUTLINE)},{ass_color(OUTLINE)},{ass_color(ACCENT)},{ass_color(ACCENT)},1,0,0,0,100,100,0,0,3,18,0,8,80,80,140,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = []
    if hook_text:
        lines.append(f"Dialogue: 2,{ass_time(0)},{ass_time(hook_seconds)},Hook,,0,0,0,,"
                     f"{{\\fad(120,200)}}{_escape(hook_text.upper())}")
    x = width // 2
    groups = group(place(words, ranges), max_chars=max_chars)
    for gi, g in enumerate(groups):
        # Nie zwei Untertitel gleichzeitig: alle stehen an derselben Stelle und lägen sonst übereinander.
        nxt = groups[gi + 1][0].t0 if gi + 1 < len(groups) else float("inf")
        end_of_group = min(g[-1].t1 + 0.15, nxt)
        for i, w in enumerate(g):
            start = w.t0
            end = min(g[i + 1].t0, nxt) if i + 1 < len(g) else end_of_group
            if end - start < 0.02:
                continue  # Wort ohne eigene Dauer: steht im nächsten Ereignis ohnehin mit da
            parts = []
            for j, other in enumerate(g):
                text = _escape(other.text.upper())
                if j == i:
                    col = ass_color(accent(other.speaker))
                    parts.append(f"{{\\c{col}\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}}{text}{{\\r}}")
                else:
                    parts.append(text)
            pop = "\\fscx92\\fscy92\\t(0,80,\\fscx100\\fscy100)" if i == 0 else ""
            lines.append(f"Dialogue: 1,{ass_time(start)},{ass_time(end)},Cap,,0,0,0,,{{\\an5\\pos({x},{y}){pop}}}" + " ".join(parts))
    return head + "\n".join(lines) + "\n"


def build_srt(words: list[CaptionWord], ranges: list[Range]) -> str:
    """Untertitel als SRT, z. B. für die Resolve-Timeline oder Plattform-Uploads."""
    def t(s: float) -> str:
        ms = int(round(s * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        sec, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"

    out = []
    groups = group(place(words, ranges), max_words=6, max_chars=36)
    for n, g in enumerate(groups, 1):
        end = min(g[-1].t1, groups[n][0].t0) if n < len(groups) else g[-1].t1
        out.append(f"{n}\n{t(g[0].t0)} --> {t(end)}\n{' '.join(w.text for w in g)}\n")
    return "\n".join(out)
