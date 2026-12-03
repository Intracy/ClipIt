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

Das Skript installiert FFmpeg, MediaMTX, Python 3.12, Node und macmon, legt `~/ClipIt/` an, baut das Dashboard,
erzeugt den Sync-Clip und richtet drei launchd-Dienste ein:

| Dienst | Aufgabe | Log |
|---|---|---|
| `de.uemedia.mediamtx` | RTMP-Empfang und Segment-Aufnahme | `~/ClipIt/logs/mediamtx.log` |
| `de.uemedia.clipit` | Director und Dashboard auf Port 8080 | `~/ClipIt/logs/clipit.log` |
| `de.uemedia.clipit-kiosk` | Dashboard im Vollbild nach der Anmeldung | `~/ClipIt/logs/kiosk.log` |

## 3. Geheimnisse und Einstellungen

```bash
open -e ~/ClipIt/.env           # ANTHROPIC_API_KEY, Twitch, OBS-Passwort
open -e ~/ClipIt/clipit.toml    # PIN, trigger_key, public_host, Twitch-Login, Presets
open -e ~/ClipIt/mediamtx.yml   # Passwort für clipit (authInternalUsers) und erlaubte IPs
launchctl kickstart -k gui/$UID/de.uemedia.mediamtx
launchctl kickstart -k gui/$UID/de.uemedia.clipit
clipit doctor                   # ~/ClipIt/venv/bin/clipit
```

`.env` hat die Rechte 600 und liegt außerhalb des Repos. In `clipit.toml` mindestens setzen:

- `[server] pin` – PIN fürs Dashboard (am Mac Mini selbst nicht nötig)
- `[server] trigger_key` – langer Zufallswert für den Stream-Deck-Knopf (`openssl rand -hex 16`)
- `[server] public_host` – die feste IP, damit Links in Push-Nachrichten funktionieren
- `[twitch] broadcaster_login` – dein Twitch-Name
- `[notify] ntfy_url` – z. B. `https://ntfy.sh/<geheimer-themenname>`, in der ntfy-App auf dem iPhone abonnieren
- `[claude.prices]` – aktuelle Preise, damit das Tagesbudget greift

## 4. Synology als Archiv

1. In DSM einen freigegebenen Ordner `ClipIt-Archiv` anlegen, Benutzer `clipit` mit Schreibrecht.
2. Am Mac: Finder → *Gehe zu → Mit Server verbinden* → `smb://<synology>/ClipIt-Archiv`, Passwort im Schlüsselbund sichern.
3. Automatisch einhängen: *Systemeinstellungen → Allgemein → Anmeldeobjekte* → das gemountete Volume hinzufügen.
4. Pfad in `clipit.toml`: `archive = "/Volumes/ClipIt-Archiv"`.

ClipIt archiviert einmal pro Stunde alle Streams vom Vortag oder älter, bei denen jeder Clip entschieden ist.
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
