# OBS: ISO-Spuren, Audio und Sync

Ziel: Neben dem normalen Stream gehen drei saubere Einzelspuren an den Mac Mini – ohne Overlays, Alerts und Szenenwechsel.

```
Programm (Twitch)  ── wie bisher: Szenen, Overlays, Alerts
ISO Facecam        ── nur Kamera (+ Mic)         → rtmp://mac:1935/facecam
ISO Game           ── nur Spielaufnahme (+ Game) → rtmp://mac:1935/game
ISO Gäste          ── nur Discord-Audio          → rtmp://mac:1935/guests
```

Die ISO-Szenen werden nie live geschaltet. *Source Record* rendert sie im Hintergrund, solange OBS streamt.

## 0. Schnellweg: fertige Szenensammlung und Profil importieren

Im Ordner [`obs/`](../obs) liegen eine importierbare **Szenensammlung** und ein **Profil** – je für 1080p- und 1440p-Canvas.
Darin ist alles aus den Abschnitten 1–4 schon eingestellt: Szenen, Quellen, Audio-Spuren, Mic-Filter, Sync-Quelle
und die drei Source-Record-Filter mit NVENC-Einstellungen.

1. **Mit deinen Daten erzeugen** (auf dem Mac Mini, setzt IP und MediaMTX-Passwort ein):
   ```bash
   ~/ClipIt/venv/bin/clipit obs-scenes --password '<Passwort aus mediamtx.yml>' --canvas 1440
   ```
   Ergebnis in `~/ClipIt/obs/`. Die Dateien im Repo haben Platzhalter (`192.168.1.50`, `BITTE-AENDERN`).
2. Auf den Streaming-PC kopieren, zusammen mit `clipit-sync.mp4` nach `C:\ClipIt\` (anderer Pfad: `--sync-file`).
3. OBS: *Profil → Importieren* → Ordner `ClipIt-Profil-1440p` wählen, dann *Profil → ClipIt 1440p*.
4. OBS: *Szenensammlung → Importieren* → `ClipIt-Szenen-1440p.json` → Haken setzen → *Importieren*,
   dann *Szenensammlung → ClipIt 1440p*.
5. **Nachziehen, was OBS nicht übertragen kann**:
   - *Kamera*: Gerät wählen (Rechtsklick → Eigenschaften).
   - *Mikrofon*: Gerät wählen, falls nicht das Windows-Standardgerät.
   - *Discord*: Fenster prüfen (Discord muss laufen).
   - *Spiel*: Game Capture steht auf „Vollbildanwendung“ mit Spielton. Bei Capture-Karte statt Game Capture:
     Quelle ersetzen und in den *Erweiterten Audioeigenschaften* auf Spur 1 + 3 legen.
   - *Einstellungen → Stream*: Twitch verbinden bzw. Stream-Key eintragen (ist bewusst nicht im Profil).
   - *Werkzeuge → WebSocket-Server-Einstellungen*: aktivieren, Passwort wie in `~/ClipIt/.env`.
6. Prüfen wie in Abschnitt 5 unten.

Die Live-Szenen (*Gameplay*, *Just Chatting*, *Pause*) sind nur ein Gerüst – baue deine Overlays, Alerts und
Browser-Quellen dort ein oder übernimm stattdessen die ISO-Szenen in deine bestehende Sammlung (Szenen kopieren
geht per Rechtsklick → Kopieren/Einfügen nicht über Sammlungen hinweg; dann Abschnitte 2–4 von Hand).

## 1. Video-Grundeinstellungen

*Einstellungen → Video*

| | Wert |
|---|---|
| Basis-Auflösung | 2560×1440 (oder 1920×1080) |
| Ausgabe-Auflösung | wie bisher für Twitch |
| FPS | 60 |

Die ISO-Spuren nutzen ihre eigene Auflösung (siehe Filter unten), unabhängig von der Twitch-Ausgabe.

## 2. Audio-Spuren trennen

*Einstellungen → Ausgabe → Ausgabemodus: Erweitert → Aufnahme → Audiospuren*: Spuren 1–4 aktivieren.
Dann *Bearbeiten → Erweiterte Audioeigenschaften*:

| Quelle | Spur 1 (Stream-Mix) | Spur 2 (Mic) | Spur 3 (Game) | Spur 4 (Gäste) |
|---|---|---|---|---|
| Mikrofon (nach Filtern) | ✔ | ✔ | | |
| Spielaudio (Application Audio Capture oder Desktop) | ✔ | | ✔ | |
| Discord (Application Audio Capture: Discord.exe) | ✔ | | | ✔ |
| Musik, Alerts, Sounds | ✔ | | | |

Musik und Alert-Sounds bleiben bewusst draußen: Sie stören Whisper, und lizenzierte Musik hat in Shorts nichts zu suchen.
Für Spiele mit lizenzierter Musik die Musik im Spiel leiser stellen oder im Layout-Preset die Game-Lautstärke senken.

## 3. Szenen anlegen

1. **Szene „ISO Facecam“**: Kamera als *Szene einfügen → Bestehende Quelle* (dieselbe Quelle wie im Programm, keine Kopie),
   auf volle Szene skaliert. Keine Rahmen, keine Overlays. Kamera-Filter (LUT, Schärfe) dürfen bleiben.
2. **Szene „ISO Game“**: Spielaufnahme (Game Capture / Capture Card) als bestehende Quelle, auf volle Szene skaliert.
3. **Szene „ISO Gäste“**: leer lassen (Ton kommt aus Spur 4). Optional ein Bild „Gäste“, damit die Spur nicht schwarz ist.
4. **Medienquelle „ClipIt Sync“** in *allen drei* ISO-Szenen (eine Quelle, dreimal als bestehende Quelle eingefügt):
   - Datei: `clipit-sync.mp4` (auf dem Mac erzeugt mit `clipit sync-clip`, auf den PC kopieren)
   - „Wiederholen“ aus, „Quelle bei Aktivierung neu starten“ aus, „Ausblenden, wenn Wiedergabe endet“ an
   - Audio-Überwachung: aus; in den Erweiterten Audioeigenschaften auf **Spur 2, 3 und 4** (nicht Spur 1, damit Twitch nichts hört)
   - Sie liegt ganz oben, ist meist unsichtbar und blitzt nur beim Sync kurz auf.

ClipIt startet die Medienquelle über obs-websocket ~8 s nach dem Streamstart. Zum manuellen Nachmessen: Quelle in OBS neu starten.

## 4. Source-Record-Filter

Rechtsklick auf die Szene in der Szenenliste → *Filter* → **+ → Source Record**. Pro ISO-Szene einer:

| Feld | ISO Facecam | ISO Game | ISO Gäste |
|---|---|---|---|
| Record Mode | None | None | None |
| Stream Mode | **Streaming** | **Streaming** | **Streaming** |
| Server | `rtmp://192.168.1.50:1935` | gleich | gleich |
| Key | `facecam?user=clipit&pass=…` | `game?user=clipit&pass=…` | `guests?user=clipit&pass=…` |
| Scale / Resolution | 1920×1080 | 2560×1440 (oder 1920×1080) | 640×360 |
| Framerate | 60 | 60 | 10 |
| Different Audio | ✔ | ✔ | ✔ |
| Audio Track | **2** | **3** | **4** |
| Encoder | NVENC H.264 | NVENC H.264 | NVENC H.264 |

Encoder-Einstellungen (Gruppe unter dem Encoder):

| | Facecam | Game | Gäste |
|---|---|---|---|
| Ratensteuerung | CBR | CBR | CBR |
| Bitrate | 20 000 kbit/s | 40 000 kbit/s | 500 kbit/s |
| Keyframe-Intervall | **1 s** | **1 s** | 1 s |
| Voreinstellung | P5 | P5 | P1 |
| Tuning | Hohe Qualität | Hohe Qualität | Niedrige Latenz |
| Mehrfachdurchgang | Zwei Durchgänge (Viertel) | Zwei Durchgänge (Viertel) | aus |
| Profil | high | high | main |
| B-Frames | 2 | 2 | 0 |
| Audio-Bitrate | 192 kbit/s | 192 kbit/s | 128 kbit/s |

Warum H.264 statt HEVC/AV1: RTMP-Empfang, Resolve und Browser-Vorschau verstehen es ohne Umweg, und Bandbreite ist im LAN kein Thema.
Das 1-Sekunden-Keyframe-Intervall macht sekundengenaue Schnitte ohne Neukodierung möglich.

## 5. Prüfen

1. Mac Mini: Dienste laufen (`clipit doctor`).
2. OBS: *Stream starten* (für den Test gern mit Twitch-Bandbreitentest `?bandwidthtest=true` im Stream-Key).
3. Dashboard → **Live**: Unter *Eingänge* sind facecam, game, guests grün, unter *Sync* stehen nach ~40 s Millisekundenwerte.
4. `ls ~/ClipIt/recordings/facecam` zeigt alle 10 s eine neue Datei.

Läuft etwas nicht: [08-betrieb.md → Fehlersuche](08-betrieb.md#fehlersuche).

## 6. Layout-Presets (Ausschnitte)

Welcher Teil der Facecam und des Spiels im 9:16-Bild landet, steht in `~/ClipIt/clipit.toml` unter `[layouts.*]`
als Anteil des Bildes (x, y, Breite, Höhe). Beispiel *Super Mario 64* (4:3-Spiel mittig im 16:9-Bild):

```toml
[layouts.sm64]
match = ["Super Mario 64"]          # greift automatisch bei dieser Twitch-Kategorie
facecam_crop = [0.0, 0.0, 1.0, 1.0]
game_crop = [0.125, 0.0, 0.75, 1.0]
```

ClipIt schneidet daraus immer das passende Seitenverhältnis mittig heraus. Im Editor lässt sich das Layout pro Clip umschalten.
