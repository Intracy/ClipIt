# Betrieb

## Ein Streamtag

| Wann | Was passiert | Was du tust |
|---|---|---|
| OBS startet den Stream | ISO-Spuren laufen an, nach ~8 s Sync-Blitz, Twitch-Kategorie → Layout-Preset | nichts |
| Während des Streams | Transkript läuft mit, alle 4 min sucht Claude Highlights, Auslöser (Stream Deck, Sprachbefehl, Zuschauer-Clips, Chat-Ausbrüche) werden sofort verarbeitet | bei Bedarf Stream-Deck-Knopf oder „Clip das“ |
| Neue Clips | Push aufs iPhone (gebündelt alle 15 min) | wenn du magst, im Feed wischen |
| Stream in OBS gestoppt | ClipIt trennt sofort die ISO-Eingänge, schließt die Aufnahme ab und startet den Endabgleich: sauberes Transkript, Untertitel neu, zweite Auswahl über den ganzen Stream. Ohne OBS-Verbindung passiert das 90 s nach dem letzten Segment. | – |
| Danach | Push „Stream ausgewertet“ | Review am iPhone, MacBook oder Mac Mini |
| Alle Clips entschieden | Archiv aufs NAS (stündlich geprüft, ab dem Folgetag) | nichts |

Freigegebene Clips liegen in `~/ClipIt/bereit-zum-posten/<Datum>/` mit einer Textdatei für Titel und Hook.

## Eingänge im Live-Reiter

Für jede ISO-Spur (Facecam, Game, Gäste) zeigt die Live-Ansicht:

- **Live-Bild** – ein Bild pro Sekunde (Keyframe), direkt vom Empfang auf dem Mac Mini. Läuft nur, solange die Live-Ansicht offen ist, und kostet kaum Rechenzeit.
- **Pegel L/R** – kräftiger Balken = Mittelwert (RMS), heller Balken = Spitze, weißer Strich = höchste Spitze der letzten 1,5 s, **CLIP** leuchtet bei Übersteuerung.

  | Bereich | Bedeutung |
  |---|---|
  | −60 … −20 dB | leise – Hintergrund, Pausen |
  | −20 … −9 dB | **Zielbereich** – Sprache und Spiel sollten hier pendeln |
  | −9 … −3 dB | laut – nur für kurze Spitzen in Ordnung |
  | −3 … 0 dB | übersteuert – Pegel der Quelle in OBS senken |

- **Kennzahlen** – Codec mit Profil, Auflösung und Bildrate, Audioformat, Datenrate, Absender-IP und Protokoll, verbunden seit, Aufnahme (mit Alter des letzten Segments), Sync-Versatz, fehlerhafte Frames.

## Verbindungen im Blick

Oben in der Live-Ansicht und auf der Setup-Seite zeigt eine Leiste den Zustand aller Verbindungen.
Ein Klick auf einen Knopf springt zur passenden Einstellung, ↻ prüft sofort alles neu.

| Knopf | prüft | Rhythmus |
|---|---|---|
| Streaming-PC (OBS) | obs-websocket erreichbar und Passwort richtig | 30 s |
| Empfang | MediaMTX läuft auf dem Mac Mini | 15 s |
| ISO-Spuren | Facecam, Game und Gäste kommen an (grau, solange kein Stream läuft) | 10 s |
| Twitch | Anmeldung mit Refresh-Token, Kanal live? | 10 min |
| Claude | API-Key gültig, gewählte Modelle verfügbar | 30 min |
| Whisper | Backend installiert, Transkript-Verzögerung | 60 min |
| Archiv (NAS) | Freigabe eingehängt und beschreibbar, freier Platz | 2 min |
| SSD | freier Platz auf dem Mac Mini (gelb unter 60 GB, rot unter 20 GB) | 1 min |
| Push | ntfy-Server erreichbar | 15 min |
| Resolve | läuft Resolve? (grau = geschlossen, nur für „In Resolve öffnen“ nötig) | 1 min |

🟢 ok · 🟡 Hinweis · 🔴 Fehler · ⚪ nicht eingerichtet oder gerade nicht nötig.

## Review

- **Kiosk (Mac Mini)**: Live-Ansicht mit Auslastung, Eingängen, Transkript, Protokoll. Review per Maus und Tastatur.
- **MacBook**: Review-Raster; Tastatur im Clip-Dialog: <kbd>A</kbd> freigeben, <kbd>R</kbd> ablehnen, <kbd>E</kbd> bearbeiten, <kbd>Esc</kbd> schließen.
  Im Editor: <kbd>I</kbd>/<kbd>O</kbd> setzen Ein- und Ausstieg an der Abspielposition, <kbd>Leertaste</kbd> spielt ab.
- **iPhone**: Feed (`/#/feed`): rechts wischen = posten, links = ablehnen mit Grund, hoch = später. Tippen schaltet den Ton.

Ablehnungsgründe und Freigaben gehen als Beispiele in jede neue Auswahl ein – Claude lernt deinen Geschmack.

## Kosten im Blick

Das Dashboard zeigt die Claude-Kosten des Tages. `[claude] daily_cost_limit_usd` stoppt automatische Auswahl und
Sichtprüfung, sobald das Limit erreicht ist; Stream-Deck-Momente werden dann mit einem Standardfenster (30 s vor bis 5 s nach
dem Druck) trotzdem gerendert. Damit das greift, Preise unter `[claude.prices]` eintragen.

## Befehle

```bash
clipit doctor                 # Umgebung prüfen
clipit ingest                 # vorhandene Segmente einlesen (nach Neustart passiert das automatisch)
clipit render <clip-id>       # Clip neu rendern
clipit final <stream-id>      # Endabgleich erneut
clipit archive <stream-id>    # archivieren (--force auch mit offenen Clips)
clipit resolve <clip-id>      # Timeline in Resolve öffnen
clipit sync-clip <datei>      # Sync-Clip für OBS erzeugen
```

Logs: `~/ClipIt/logs/`. Dienste neu starten: `launchctl kickstart -k gui/$UID/de.uemedia.clipit`.

## Fehlersuche

| Symptom | Ursache und Lösung |
|---|---|
| Browser zeigt „Internal Server Error“ oder `PermissionError` | Meist macOS-Datenschutz: Repo oder ClipIt-Ordner liegen in *Schreibtisch*, *Dokumente* oder *Downloads*, auf die ein Hintergrunddienst nicht zugreifen darf. Repo nach `~/ClipIt-src` verschieben und `scripts/install-macmini.sh` erneut ausführen – oder *Systemeinstellungen → Datenschutz & Sicherheit → Festplattenvollzugriff* für `~/ClipIt/venv/bin/python3` erlauben. Die genaue Ursache steht in `~/ClipIt/logs/clipit.log`. |
| Eingang bleibt grau | OBS streamt nicht, falscher Key/Passwort, Firewall. `tail -f ~/ClipIt/logs/mediamtx.log` zeigt abgelehnte Verbindungen. |
| „Sync-Signal nicht gefunden“ | Medienquelle „ClipIt Sync“ fehlt in einer ISO-Szene oder liegt nicht auf Spur 2–4. In OBS neu starten; ClipIt misst beim nächsten Stream erneut. Ohne Sync laufen Spuren auf Wanduhr (meist < 100 ms Versatz). |
| Transkript-Verzögerung wächst | Mac überlastet. `live_model` auf `mlx-community/whisper-base-mlx` stellen oder Gäste-Spur abschalten. |
| Clip „Fehler: Spur fehlt“ | Eine ISO-Spur ist mitten im Stream abgebrochen. Im Editor Layout auf „Nur Facecam“ stellen und neu rendern. |
| Zu viele/zu wenige Chat-Auslöser | In `[chat]` `spike_factor` und `min_messages` anpassen; kleiner Chat: `min_messages = 5`, großer Chat: `spike_factor = 4`. |
| Untertitel in falscher Schrift | `scripts/fetch-fonts.sh`, dann neu rendern. |
| „Resolve läuft nicht oder externe Skriptsteuerung ist aus“ | Resolve Studio starten, Einstellung *Externe Skriptsteuerung: Lokal*. |
| Archiv meldet „nicht eingehängt“ | SMB-Freigabe im Finder verbinden. |
| SSD voll | Dashboard zeigt freie Stunden. Alte Streams entscheiden und archivieren; im Notfall `clipit archive <id> --force`. |

## Datensicherung

Die Datenbank `~/ClipIt/clipit.db` enthält Transkripte, Signale und Rezepte. Beim Archivieren landet pro Stream
eine vollständige Kopie als `stream.json` auf dem NAS. Für Time Machine: `~/ClipIt/recordings` und `~/ClipIt/work` ausschließen.
