# Mac Mini einrichten

Der Mac Mini nimmt die Spuren an, transkribiert, wählt aus, rendert und zeigt das Dashboard – rund um die Uhr,
ohne dass du ihn anfassen musst.

## 1. Grundlagen

- macOS aktuell, Benutzer mit automatischer Anmeldung (*Systemeinstellungen → Benutzer → Automatisch anmelden*),
  damit Kiosk und Dienste nach einem Neustart von selbst kommen.
- Feste IP (z. B. `192.168.1.50`) am Router reservieren; Ethernet 2,5 GbE.
- *Systemeinstellungen → Energie*: „Ruhezustand verhindern, wenn Bildschirm aus“ an, „Nach Stromausfall automatisch starten“ an
  (das Installationsskript setzt beides zusätzlich per `pmset`).
- Xcode-Befehlszeilenwerkzeuge: `xcode-select --install`
- Homebrew: <https://brew.sh>
- Optional für den Kiosk: Google Chrome (echter Vollbild-Kiosk). Sonst nimmt ClipIt Safari.

## 2. Installation

```bash
git clone https://github.com/Intracy/ClipIt.git ~/ClipIt-src
~/ClipIt-src/scripts/install-macmini.sh
```

Das Skript installiert FFmpeg (`ffmpeg-full`, mit Untertitel-Filter), MediaMTX, Node und macmon (Homebrew) sowie Python 3.13 von python.org
(fragt dafür einmal nach dem Mac-Passwort), legt `~/ClipIt/` an, baut das Dashboard,
erzeugt den Sync-Clip und richtet drei launchd-Dienste ein:

| Dienst | Aufgabe | Log |
|---|---|---|
| `de.uemedia.mediamtx` | RTMP-Empfang und Segment-Aufnahme | `~/ClipIt/logs/mediamtx.log` |
| `de.uemedia.clipit` | Director und Dashboard auf Port 8080 | `~/ClipIt/logs/clipit.log` |
| `de.uemedia.clipit-kiosk` | Dashboard im Vollbild nach der Anmeldung | `~/ClipIt/logs/kiosk.log` |

> [!IMPORTANT]
> **Lokales Netzwerk freigeben.** Beim ersten Start fragt macOS, ob *Python* Geräte im lokalen Netzwerk finden darf –
> mit **Erlauben** bestätigen. Ohne Freigabe erreicht ClipIt OBS nicht, obwohl IP und Port stimmen; im Log steht dann
> `OBS nicht erreichbar ([Errno 65] No route to host)`. Nachträglich: *Systemeinstellungen → Datenschutz & Sicherheit →
> Lokales Netzwerk* → Python einschalten, dann `launchctl kickstart -k "gui/$UID/de.uemedia.clipit"`.
>
> Deshalb nutzt ClipIt das Python von python.org und nicht das von Homebrew: Homebrew-Python ist nur ad-hoc signiert,
> und macOS verwirft die Freigabe nach jedem Python-Update. Ein älteres Homebrew-venv ersetzt das Installationsskript
> beim nächsten Lauf automatisch (das alte bleibt als `~/ClipIt/venv.alt-<Datum>` liegen).

## 3. Einstellungen im Dashboard

Alles Weitere geht im Browser: `http://<mac-ip>:8080` → **Setup** (Start-PIN `2468`, dort gleich ändern).

| Abschnitt | Was |
|---|---|
| Dashboard & Stream Deck | PIN, feste IP des Mac Mini, Stream-Deck-Schlüssel (Knopf „Neuen Schlüssel erzeugen“) samt fertiger Stream-Deck-Adresse |
| Empfang aus OBS | Passwort für die ISO-Spuren (schreibt `mediamtx.yml`, startet MediaMTX neu) und Download der OBS-Szenensammlung |
| Claude | API-Key, Modelle, Intervall, Clip-Budget, Tageslimit, Preise |
| Twitch | Kanal, Client-ID/-Secret, Refresh-Token, Verzögerung |
| Chat-Reaktionen | Schwellen und eigene Emotes |
| Streaming-PC | IP des OBS-Rechners (oder „Im Netzwerk suchen“), WebSocket-Port und -Passwort, optional „nur dieser PC darf senden“ |
| Transkription, Clips, Push, Archiv, Resolve, Layout-Presets | alles Übrige |

Jeder Dienst hat einen **Testen**-Knopf (funktioniert auch mit frisch eingetippten, noch nicht gespeicherten Zugangsdaten).
**Speichern & neu starten** legt vorher `clipit.toml.bak` an. Zugangsdaten landen in `~/ClipIt/.env` (Rechte 600)
und werden im Dashboard nie wieder angezeigt.

Von Hand geht es weiterhin:

```bash
open -e ~/ClipIt/clipit.toml ~/ClipIt/.env ~/ClipIt/mediamtx.yml
launchctl kickstart -k gui/$UID/de.uemedia.clipit
```

## 4. Synology als Archiv

1. In DSM einen freigegebenen Ordner `ClipIt-Archiv` anlegen, Benutzer `clipit` mit Schreibrecht.
2. Am Mac: Finder → *Gehe zu → Mit Server verbinden* → `smb://<synology>/ClipIt-Archiv`, Passwort im Schlüsselbund sichern.
3. Automatisch einhängen: *Systemeinstellungen → Allgemein → Anmeldeobjekte* → das gemountete Volume hinzufügen.
4. Pfad in `clipit.toml`: `archive = "/Volumes/ClipIt-Archiv"`.

ClipIt archiviert einmal pro Stunde alle Streams vom Vortag oder älter, bei denen jeder Clip entschieden ist.
Pro Stream entsteht ein Ordner `<Jahr>/<Datum_Uhrzeit>/` mit:

| Datei | Inhalt |
|---|---|
| `spuren/facecam.mp4`, `spuren/game.mp4`, `spuren/guests.mp4` | das Rohmaterial je Spur als **eine** durchgehende Datei – verlustfrei aus den 10-s-Segmenten zusammengefügt, ohne Neukodierung |
| `spuren/<spur>_teil2.mp4` … | nur falls der Empfang unterbrochen war oder sich das Format geändert hat (z. B. andere Auflösung nach OBS-Neustart) – so bleibt die Zeitachse jeder Datei korrekt |
| `clips/` | alle gerenderten Clips |
| `stream.json` | Transkript, Signale, Rezepte und die genaue Startzeit jeder Spur-Datei |
| `SHA256SUMS` | Prüfsummen aller Dateien |

Die lokalen Segmente löscht ClipIt erst, wenn Länge und Spuren jeder zusammengefügten Datei geprüft sind.
Die Spur-Dateien lassen sich direkt in Resolve oder Premiere importieren.
Ist das NAS nicht eingehängt, bleibt alles lokal und das Dashboard meldet es.

## 5. Whisper-Modelle

Beim ersten Start lädt MLX-Whisper die Modelle von Hugging Face (~0,5 GB *small*, ~1,6 GB *large-v3-turbo*).
Danach läuft alles lokal. Vorab laden:

```bash
~/ClipIt/venv/bin/python -c "import mlx_whisper, numpy as np; [mlx_whisper.transcribe(np.zeros(16000, dtype=np.float32), path_or_hf_repo=m) for m in ('mlx-community/whisper-small-mlx','mlx-community/whisper-large-v3-turbo')]"
```

## 6. Erreichbarkeit

- Mac Mini selbst: Kiosk zeigt `http://127.0.0.1:8080` (ohne PIN).
- MacBook, iPhone im WLAN: `http://192.168.1.50:8080` → PIN. Auf dem iPhone *Teilen → Zum Home-Bildschirm*:
  öffnet direkt den Wisch-Feed im Vollbild.
- Von unterwegs: nicht offen ins Internet stellen. Wenn gewünscht, über Tailscale auf den Mac Mini (`tailscale serve 8080`).

## 7. Updates

```bash
~/ClipIt-src/scripts/update.sh
```
