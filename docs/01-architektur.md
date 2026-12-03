# Architektur und Entscheidungen

## Zeitachse

Alles in ClipIt hat einen Zeitstempel in **Unix-Zeit des Mac Mini** (Sekunden, mit Nachkommastellen):
Segmente, Wörter, Signale, Stream-Deck-Drücke, Twitch-Clips, Clip-Rezepte. So passen Material aus
drei Spuren, Transkript und Ereignisse ohne Umrechnung zusammen.

- **Segmente**: MediaMTX benennt jede Datei nach ihrer Startzeit (`2026-12-03_20-15-00-123456.mp4`).
  Ein Segment ist abgeschlossen, sobald das nächste existiert oder die Datei 30 s nicht mehr wächst.
- **Sync**: Die Wanduhr des Empfangs ist pro Spur leicht verschoben (Encoder-Puffer, Netzwerk).
  Beim Streamstart spielt OBS die Medienquelle *ClipIt Sync* (Blitz + 100 ms Piepton bei 1 kHz) in allen
  ISO-Szenen. ClipIt sucht den Ton per Goertzel-Filter und speichert pro Spur eine Korrektur (z. B. Game −180 ms).

## Datenfluss

```
MediaMTX-Segmente ─► Aufnahme-Index (SQLite) ─┬─► Live-Whisper (Mic, Gäste) ─► Wörter ─┬─► Sprachbefehl
                                              └─► Lautheit (Mic, Game) ─► Signale ────┤
Twitch (Clips, Chat, Events) · OBS (Szenen) ─────────────────────────────► Signale ────┤
Stream Deck · Dashboard ─────────────────────────────────────────────────► Momente ────┤
                                                                                        ▼
                                             Claude (Fenster alle 4 min · Momente sofort · Endabgleich)
                                                                                        ▼
                                             Clip-Rezept (JSON) ─► FFmpeg-Render ─► QA ─► Review
                                                                └─► Resolve-Export (auf Abruf)
```

## Das Clip-Rezept

Ein Clip ist vollständig durch sein Rezept beschrieben (`director/src/clipit/models.py → Recipe`):
Zeitbereich, optionaler Cold Open, Layout, Ausschnitte, Titel, Hook-Text, Untertitel-Wörter.
FFmpeg und Resolve bauen beide daraus; der Editor im Dashboard ändert nur das Rezept und löst
einen neuen Render aus (Version +1). Dadurch bleibt jede Änderung nachvollziehbar und das
Rohmaterial unangetastet.

## Entscheidungen

| Frage | Entscheidung | Warum |
|---|---|---|
| Übertragung PC → Mac | RTMP aus *Source Record* an MediaMTX, H.264 NVENC, 1 s Keyframes | Läuft auf vorhandener Hardware, kein Zusatzgerät. Im LAN mit 2,5 GbE sind 60–80 Mbit/s für drei Spuren problemlos. SRT bleibt als Option. Keine Neukodierung auf dem Mac. |
| Aufnahme | MediaMTX schreibt fMP4-Segmente (10 s) | Wachsende Dateien sind live lesbar, ein Absturz kostet höchstens ein Segment. |
| Spuren | Getrennte ISO-Spuren statt Programmbild | Freier Zuschnitt für 9:16, Mic sauber für Whisper, Game-Lautstärke regelbar. |
| Transkript | MLX-Whisper *small* live, *large-v3-turbo* nach dem Stream | Live schnell genug für den Sprachbefehl, danach Untertitel in hoher Qualität. |
| Auswahl | Claude Haiku live, Sonnet für Endabgleich | Günstig im Dauerbetrieb, stark beim Gesamtblick. Tagesbudget begrenzt die Kosten. |
| Render | FFmpeg mit VideoToolbox | Vollautomatisch, reproduzierbar, Sekunden pro Clip. |
| Resolve | Auf Abruf („In Resolve öffnen“) statt im Dauerbetrieb | Resolve ist für Feinschnitt da, nicht als Render-Server. Weniger Fehlerquellen live. |
| Review | Immer durch dich | Nichts geht ohne Freigabe raus. |
| Archiv | Täglich, erst wenn alle Clips entschieden sind, mit SHA-256 | Mac-SSD (500 GB) bleibt frei, nichts geht verloren. |
| Sprache | Python (Director), TypeScript (Dashboard) | Whisper/MLX, FFmpeg, Anthropic SDK, Resolve-API sind in Python zuhause. Rust brächte hier keinen Vorteil. |

## Speicher

| Spur | Bitrate | pro Stunde |
|---|---|---|
| Facecam 1080p60 | 20 Mbit/s | ~9 GB |
| Game 1440p60 oder 1080p60 | 40 Mbit/s | ~18 GB |
| Gäste (Audio) | 0,2 Mbit/s | ~0,1 GB |

Rund **30 GB pro Streamstunde**. Bei 500 GB SSD und täglichem Archiv reicht das für mehrere lange Streams am Stück.
Das Dashboard zeigt die verbleibenden Aufnahmestunden.

## Komponenten im Code

| Modul | Aufgabe |
|---|---|
| `ingest/segments.py` | Segmente finden, Zeiten lesen, Concat-Listen für Zeitbereiche |
| `ingest/sync.py` | Sync-Ton finden, Sync-Clip für OBS erzeugen |
| `transcribe/` | Whisper-Backends (MLX, faster-whisper), Live-Transkription mit 2 s Überlappung |
| `signals/` | Lautheit, Sprachbefehl, Twitch (Helix + EventSub), OBS (WebSocket v5) |
| `highlights/` | Prompts, Claude-Aufruf, Kandidaten parsen, Duplikate und Budget |
| `render/` | Layout-Geometrie, ASS-Untertitel, FFmpeg-Render, Qualitätsprüfung |
| `resolve/` | ProRes-Export mit Manifest, Timeline-Skript, Agent-Modus über MCP |
| `worker.py` | Der Director: alle Schleifen, Review-Aktionen, Endabgleich, Archiv |
| `api/app.py` | HTTP/WebSocket, PIN, Auslieferung des Dashboards |
