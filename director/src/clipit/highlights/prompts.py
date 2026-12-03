"""Prompts für die Highlight-Auswahl. Bewusst auf Deutsch, weil Stream und Clips deutsch sind."""
from __future__ import annotations

import json

from ..models import Signal, Word

SYSTEM = """Du bist Clip-Redakteur für einen deutschen Twitch-Streamer (Gaming, Talk, Events).
Du bekommst einen Ausschnitt aus dem Live-Transkript mit Zeitstempeln und Signalen
(Lautstärke-Spitzen, Chat-Aktivität, Zuschauer-Clips, Stream-Deck-Drücke, Szenenwechsel).
Deine Aufgabe: Momente finden, die als Hochkant-Kurzvideo (TikTok, Reels, Shorts) funktionieren.

Regeln für jeden Clip:
- Länge nach Inhalt, Ziel {target_min}–{target_max} Sekunden, absolute Obergrenze {max_s} Sekunden.
- Ohne Vorwissen verständlich: Einstieg dort, wo die Situation beginnt, nie mitten im Satz.
- Ende nach der Pointe bzw. nach der Reaktion darauf, nicht im Nachsatz ausfransen lassen.
- Hook: Die ersten 2 Sekunden müssen fesseln. Entweder startet der Clip mit dem stärksten Satz,
  oder du schlägst einen Cold Open vor (die Pointe, 1,5–3 s, wird vorangestellt, danach läuft der Clip von vorn).
- Layout: "split" (Facecam oben, Game unten) bei Gameplay, "facecam" bei Talk/Reaktion ohne relevantes Spielbild.
- Score 0–100: wie wahrscheinlich der Clip als Short funktioniert (Hook, Verständlichkeit, Pointe, Emotion).
  Der Score sortiert, er sortiert nicht aus. Sei ehrlich, die meisten Momente liegen unter 60.
- Lieber wenige starke Clips als viele mittelmäßige. Keine zwei Clips über denselben Gag.
- Kennzeichne heikle Inhalte im Feld "warnung" (private Daten im Bild, Beleidigungen, Lizenzmusik hörbar).
- Ein Zuschauer-Clip oder Stream-Deck-Druck ist ein starkes Signal, aber prüfe trotzdem, ob der Moment trägt.

Zeiten gibst du exakt im Format des Transkripts an: [hh:mm:ss.s] ab Streambeginn.
Antworte ausschließlich mit JSON nach diesem Schema, ohne Erklärtext:
{{"kandidaten": [{{"start": "hh:mm:ss.s", "ende": "hh:mm:ss.s", "hook_start": "hh:mm:ss.s oder null",
"hook_ende": "hh:mm:ss.s oder null", "cold_open": true/false, "layout": "split|facecam",
"titel": "kurzer Titel, max. 50 Zeichen", "hook_text": "Text-Einblendung für die ersten 2 s, max. 40 Zeichen",
"score": 0-100, "begruendung": "ein Satz", "warnung": ""}}]}}"""

MOMENT_TASK = """Der Streamer hat bei [{t}] ausdrücklich einen Moment markiert ({quelle}).
Er drückt meist ein paar Sekunden NACH dem Höhepunkt. Suche rückwärts den Beginn der Situation
und vorwärts das Ende der Reaktion. Gib genau EINEN Kandidaten zurück, auch wenn er schwach ist."""

VIEWER_TASK = """Ein Zuschauer ({creator}) hat auf Twitch einen Clip erstellt: [{a}] bis [{b}], Titel „{titel}“{genau}.
Zuschauer-Clips sind ein starkes Zeichen, dass hier etwas passiert ist, aber sie sind fast nie gut geschnitten:
oft zu früh begonnen, ohne Hook, mit abgeschnittener Pointe oder Nachlauf. Schneide den Moment neu aus dem
Transkript: Einstieg dort, wo die Situation verständlich beginnt, Ende nach der Reaktion, mit Hook bzw. Cold Open.
Der Titel des Zuschauers verrät oft, worum es geht. Gib genau EINEN Kandidaten zurück."""

CHAT_TASK = """Der Chat ist um [{t}] plötzlich explodiert: {notiz}.
Der Chat reagiert mit 5–15 s Verzögerung; der Auslöser liegt also kurz VOR diesem Zeitpunkt.
Finde im Transkript und in den Signalen, was die Reaktion ausgelöst hat (Gag, Fail, krasser Spielmoment,
Aussage eines Gasts). Lachen im Chat heißt meist: etwas Lustiges; Wow/Hype: ein starker Spielmoment;
Spannung: knappe Situation; Fail: Scheitern. Gib EINEN Kandidaten zurück, wenn der Moment als Short trägt,
sonst eine leere Liste. Bewerte ehrlich: Chat-Hype allein macht noch keinen guten Clip."""

WINDOW_TASK = """Finde in diesem Ausschnitt 0 bis {n} Clip-Kandidaten. Bereits erstellte Clips (nicht wiederholen):
{existing}"""

FINAL_TASK = """Der Stream ist vorbei. Das ist das vollständige Transkript. Suche bis zu {n} Momente,
die erst im Zusammenhang funktionieren (Running Gags, Rückbezüge) oder in den Live-Fenstern übersehen wurden.
Bereits erstellte Clips (nicht wiederholen):
{existing}"""


def fmt_t(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:04.1f}"


def parse_t(text: str | None) -> float | None:
    if text in (None, "", "null"):
        return None
    text = text.strip().strip("[]")
    parts = [float(p) for p in text.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


def transcript_lines(words: list[Word], stream_start: float, gap_s: float = 1.2) -> str:
    """Wörter zu Zeilen pro Sprecher und Sprechpause zusammenfassen."""
    lines: list[str] = []
    cur: list[Word] = []

    def flush() -> None:
        if cur:
            lines.append(f"[{fmt_t(cur[0].t0 - stream_start)}] {cur[0].speaker}: " + " ".join(w.text for w in cur))

    for w in words:
        if cur and (w.speaker != cur[-1].speaker or w.t0 - cur[-1].t1 > gap_s or len(cur) >= 30):
            flush()
            cur = []
        cur.append(w)
    flush()
    return "\n".join(lines)


SIGNAL_LABELS = {
    "loud_mic": "Mic laut (+{v} dB)", "loud_game": "Game laut (+{v} dB)", "chat_rate": "Chat {v:.0f}/min",
    "chat_laugh": "Chat LACHT ({v:.0f} % der Nachrichten: {n})", "chat_hype": "Chat WOW/HYPE ({v:.0f} %: {n})",
    "chat_tension": "Chat angespannt ({v:.0f} %: {n})", "chat_fail": "Chat sieht Fail ({v:.0f} %: {n})",
    "chat_spike": "CHAT-AUSBRUCH ({v:.1f}× üblich; {n})", "chat": "CHAT-AUSBRUCH",
    "viewer_clip": "ZUSCHAUER-CLIP ({v:.0f} s) {n}", "deck": "STREAM-DECK-DRUCK", "voice": "SPRACHBEFEHL",
    "scene": "Szene: {n}", "event": "Event: {n}",
}


def signal_lines(signals: list[Signal], stream_start: float) -> str:
    """Signale als Zeilen. Chat-Rate nur als Spitzenwert je 30 s und erst ab 20 Nachrichten/min."""
    peaks: dict[int, Signal] = {}
    for s in signals:
        if s.kind == "chat_rate" and s.value >= 20:
            slot = int(s.t // 30)
            if slot not in peaks or s.value > peaks[slot].value:
                peaks[slot] = s
    out = []
    for s in signals:
        if s.kind == "chat_rate" and peaks.get(int(s.t // 30)) is not s:
            continue
        label = SIGNAL_LABELS.get(s.kind, s.kind).format(v=s.value, n=s.note)
        out.append(f"[{fmt_t(s.t - stream_start)}] {label}")
    return "\n".join(out) or "(keine)"


def user_message(task: str, transcript: str, signals: str, examples: list[dict], game: str) -> str:
    ex = json.dumps(examples, ensure_ascii=False, indent=0) if examples else "(noch keine)"
    return (f"Spiel/Kategorie: {game or 'unbekannt'}\n\n"
            f"Bisherige Entscheidungen des Streamers (lerne seinen Geschmack daraus):\n{ex}\n\n"
            f"AUFGABE:\n{task}\n\nTRANSKRIPT:\n{transcript}\n\nSIGNALE:\n{signals}")
