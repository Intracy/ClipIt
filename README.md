<p align="center">
  <img src="docs/assets/banner.svg" alt="ClipIt – Automatische 9:16-Clips aus deinem Twitch-Stream" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Intracy/ClipIt/actions/workflows/ci.yml"><img src="https://github.com/Intracy/ClipIt/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.13-b794ff?logo=python&logoColor=white&labelColor=13101c" alt="Python 3.13">
  <img src="https://img.shields.io/badge/macOS-Apple%20Silicon-b794ff?logo=apple&logoColor=white&labelColor=13101c" alt="macOS">
  <img src="https://img.shields.io/badge/OBS-Source%20Record-3de0e8?logo=obsstudio&logoColor=white&labelColor=13101c" alt="OBS">
  <img src="https://img.shields.io/badge/Claude-Highlight--Auswahl-3de0e8?labelColor=13101c" alt="Claude">
</p>

<p align="center">
  <b>Du streamst. ClipIt schneidet.</b><br>
  ClipIt hört deinem Twitch-Stream live zu, findet die besten Momente, schneidet sie zu Hochkant-Clips mit<br>
  wortweisen Untertiteln – und du entscheidest per Wisch am iPhone, was gepostet wird.
</p>

<p align="center">
  <a href="#-schnellstart">Schnellstart</a> ·
  <a href="#-features">Features</a> ·
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-so-funktioniert-es">So funktioniert es</a> ·
  <a href="docs/">Doku</a>
</p>

<br>

<p align="center">
  <img src="docs/assets/screen-live.png" alt="ClipIt Live-Ansicht: Stream-Status, Auslastung, Eingänge, Live-Transkript" width="100%">
</p>

## ✨ Features

<table>
<tr>
<td width="33%" valign="top">

### 🎥 Saubere Einzelspuren
Facecam, Game und Discord-Gäste kommen als getrennte ISO-Spuren aus OBS – ohne Overlays und Alerts. ClipIt misst den Versatz automatisch per Sync-Blitz.

</td>
<td width="33%" valign="top">

### 🗣️ Live-Transkript
Whisper auf Apple Silicon transkribiert dich und deine Gäste wortgenau mit. Nach dem Stream gibt es eine zweite, saubere Fassung mit dem großen Modell.

</td>
<td width="33%" valign="top">

### 🧠 Highlight-Auswahl mit Claude
Alle paar Minuten sucht Claude Momente mit Hook, Pointe und Kontext – 20–45 s, nie über 60 s. Lernt aus deinen Freigaben und Ablehnungen.

</td>
</tr>
<tr>
<td valign="top">

### ✂️ Vier Auslöser
**Stream-Deck-Knopf** (setzt auch einen Twitch-Marker), **„Clip das“** per Stimme, **Zuschauer-Clips** (von Claude aus deinen eigenen Spuren neu geschnitten) und **Chat-Ausbrüche**: Lacht der Chat plötzlich mit KEKW-Wellen oder eskaliert mit Pog, sucht Claude, was gerade passiert ist.

</td>
<td valign="top">

### 📱 Fertig für TikTok, Reels, Shorts
9:16 mit Facecam oben und Game unten oder nur Facecam, Cold Open, Untertitel im TikTok-Stil, Lautheit auf −14 LUFS.

</td>
<td valign="top">

### 🛡️ Automatische Prüfung
Länge, Schwarzbild, Stille, Lautheit – und optional ein Blick von Claude auf private Daten im Bild, bevor ein Clip ins Review geht.

</td>
</tr>
<tr>
<td valign="top">

### 👆 Review überall
Kiosk-Dashboard am Mac Mini, Wisch-Feed am iPhone, Schnell-Editor am MacBook. Nichts geht ohne deine Freigabe raus.

</td>
<td valign="top">

### 🎬 DaVinci Resolve auf Knopfdruck
„In Resolve öffnen“ baut eine 9:16-Timeline mit getrennten Spuren für Facecam, Game, Untertitel und Audio – für den Feinschliff.

</td>
<td valign="top">

### 🗄️ Archiv aufs NAS
Sind alle Clips eines Tages entschieden, wandern Rohmaterial, Clips und Transkript mit SHA-256-Prüfung auf die Synology – pro Spur als **eine** durchgehende Videodatei, verlustfrei aus den Segmenten zusammengefügt.

</td>
</tr>
</table>

Dazu: Live-Bild, Pegel und Kennzahlen für jede ISO-Spur, automatisches Stoppen mit dem OBS-Stream, Status-Leiste für alle Verbindungen (OBS, Empfang, Twitch, Claude, NAS …), Einstellungen komplett im Browser, Push-Nachrichten über ntfy, Tagesbudget für Claude-Kosten, Layout-Presets pro Spiel (automatisch nach Twitch-Kategorie), PIN-Schutz, Endabgleich nach dem Stream.

## 📸 Screenshots

<table>
<tr>
<td width="72%"><img src="docs/assets/screen-dialog.png" alt="Review: Clip ansehen, freigeben, ablehnen, bearbeiten"></td>
<td width="28%" rowspan="2"><img src="docs/assets/screen-feed.png" alt="iPhone-Feed: rechts posten, links ablehnen"></td>
</tr>
<tr>
<td><img src="docs/assets/screen-editor.png" alt="Editor: Ein- und Ausstieg, Cold Open, Layout, Titel, Untertitel"></td>
</tr>
<tr>
<td><b>Review</b> mit Begründung von Claude, QA-Werten und Tastaturkürzeln<br><b>Editor</b> mit Trimmleiste, Signalen, Cold Open und klickbarem Transkript</td>
<td><b>Feed</b> fürs iPhone: wischen statt klicken</td>
</tr>
</table>

<p align="center">
  <img src="docs/assets/clips-output.png" alt="Fertige Clips: Hook-Einblendung, wortweise Untertitel, Facecam oben und Game unten" width="80%"><br>
  <sub>Fertige Clips aus der Demo: Hook-Box am Anfang, das gesprochene Wort leuchtet violett, Gäste in Cyan. (Synthetisches Testbild statt Kamera und Spiel.)</sub>
</p>

## ⚙️ So funktioniert es

```mermaid
flowchart LR
  subgraph PC["Streaming-PC · OBS · RTX 5080"]
    P["Programm"] --> T(("Twitch"))
    F["ISO Facecam"]
    G["ISO Game"]
    D["ISO Gäste"]
  end
  subgraph MAC["Mac Mini · Apple Silicon"]
    M["MediaMTX<br/>10-s-Segmente"] --> W["Whisper<br/>Live-Transkript"]
    M --> S["Signale<br/>Lautheit · Chat · Events"]
    W --> C{"Claude<br/>Highlight-Auswahl"}
    S --> C
    C --> R["FFmpeg-Render<br/>9:16 · Untertitel · −14 LUFS"]
    R --> Q["QA"] --> UI["Dashboard<br/>Review"]
    UI -. auf Abruf .-> DR["DaVinci Resolve"]
  end
  F & G & D -- "RTMP · 2,5 GbE" --> M
  SD["Stream Deck · „Clip das“ · Zuschauer-Clips · Chat-Ausbrüche"] --> C
  UI -- "freigegeben" --> OUT["📁 Bereit zum Posten"]
  UI -- "Tagesende" --> NAS[("Synology")]
```

1. OBS schickt neben dem Stream drei Einzelspuren per RTMP an **MediaMTX** auf dem Mac Mini (Plugin *Source Record*).
2. **Whisper** transkribiert mit, ClipIt sammelt **Signale** – Lautstärke-Spitzen, Chat-Rate und Chat-Stimmung (Lachen, Wow, Spannung, Fail anhand der Emotes), Subs, Bits, Raids, Szenen.
3. **Claude** liest Transkript und Signale und liefert Clip-Vorschläge mit Titel, Hook und Begründung.
4. **FFmpeg** baut daraus den Clip, die **QA** prüft ihn, das **Dashboard** zeigt ihn dir – und schickt eine Push-Nachricht.
5. Nach dem Stream: sauberes Transkript, zweite Auswahl über den ganzen Stream, später das **Archiv** aufs NAS.

Details und Entscheidungen: [docs/01-architektur.md](docs/01-architektur.md)

## 🚀 Schnellstart

**Was du brauchst**

| | |
|---|---|
| 🖥️ Streaming-PC | Windows, OBS ≥ 31, NVIDIA-GPU mit NVENC, Plugin [Source Record](https://obsproject.com/forum/resources/source-record.1285/) |
| 🍎 Mac Mini | Apple Silicon, ≥ 16 GB RAM, ≥ 256 GB frei, [Homebrew](https://brew.sh), Kabel im selben Netz wie der PC |
| 🔑 Zugänge | [Anthropic-API-Key](https://console.anthropic.com/), optional [Twitch-App](https://dev.twitch.tv/console/apps) für Zuschauer-Clips und Marker |
| ➕ Optional | Synology/NAS fürs Archiv · Elgato Stream Deck · DaVinci Resolve Studio · [ntfy](https://ntfy.sh)-App fürs iPhone |

### 1 · Mac Mini installieren

```bash
git clone https://github.com/Intracy/ClipIt.git ~/ClipIt-src
~/ClipIt-src/scripts/install-macmini.sh
```

Das Skript installiert FFmpeg, MediaMTX, Python und Node, baut das Dashboard, legt `~/ClipIt/` an und startet drei Hintergrunddienste (Empfang, ClipIt, Kiosk).

### 2 · Einstellungen im Browser eintragen

Dashboard öffnen (`http://<mac-ip>:8080`, PIN `2468` – gleich ändern) → **Setup**. Dort stehen alle Einstellungen
mit Erklärung und **Testen**-Knopf: API-Key, Twitch, OBS-WebSocket, Empfangs-Passwort, Push, NAS, Clip-Längen,
Chat-Emotes, Layout-Presets. **Speichern** schreibt in die Dateien auf dem Mac Mini (`~/ClipIt/clipit.toml`,
Zugangsdaten in `~/ClipIt/.env`, Passwort in `~/ClipIt/mediamtx.yml`) und startet ClipIt neu.

Zugangsdaten zeigt das Dashboard nie an, nur „gesetzt“. Von Hand bearbeiten geht weiterhin; danach
`launchctl kickstart -k gui/$UID/de.uemedia.clipit`.

### 3 · OBS einrichten (Streaming-PC)

| Schritt | Was |
|---|---|
| Audio trennen | *Erweiterte Audioeigenschaften*: Mic → Spur 2, Game → Spur 3, Discord → Spur 4 (alle zusätzlich auf Spur 1) |
| ISO-Szenen | „ISO Facecam“, „ISO Game“, „ISO Gäste“ – nur die nackte Quelle, keine Overlays |
| Sync | [`obs/clipit-sync.mp4`](obs/clipit-sync.mp4) als Medienquelle „ClipIt Sync“ in alle drei ISO-Szenen, Audio auf Spur 2–4 |
| Source Record | Filter auf jede ISO-Szene: *Stream Mode: Streaming*, Server `rtmp://<mac-ip>:1935`, Key `facecam?user=clipit&pass=…`, NVENC H.264, Keyframe 1 s, Audio-Spur 2/3/4 |
| WebSocket | *Werkzeuge → WebSocket-Server* an, Passwort wie in `.env` |

**Schneller:** Im Dashboard unter *Setup → Empfang aus OBS* die fertige Szenensammlung samt Profil und Sync-Clip
als ZIP herunterladen (mit deiner Mac-IP und deinem Passwort) und in OBS *Profil → Importieren* und
*Szenensammlung → Importieren*. Danach nur noch Kamera, Mikrofon und Twitch-Key wählen.

Ausführlich mit allen Werten: [docs/03-obs.md](docs/03-obs.md) · Kurzfassung: [obs/README.md](obs/README.md)

### 4 · Stream Deck (optional)

Aktion **System → Website**, im Hintergrund:

```
http://<mac-ip>:8080/api/trigger/deck?key=<trigger_key>
```

### 5 · Loslegen

Stream starten – nach ~40 s zeigt das Dashboard alle Eingänge grün und den gemessenen Sync.

| Wo | Adresse |
|---|---|
| Mac Mini (Kiosk, startet automatisch) | `http://127.0.0.1:8080` |
| MacBook | `http://<mac-ip>:8080` |
| iPhone (Feed, *Zum Home-Bildschirm* hinzufügen) | `http://<mac-ip>:8080/#/feed` |

> [!TIP]
> **Erst mal nur ausprobieren?** `clipit demo` legt einen synthetischen Stream mit fertigen Clips an und startet das Dashboard auf Port 8080 – ganz ohne OBS, Twitch oder API-Key.
>
> ```bash
> (cd dashboard && npm ci && npm run build)
> cd director && python3 -m venv .venv && .venv/bin/pip install -e . && .venv/bin/clipit demo
> ```
> Dann `http://127.0.0.1:8080` öffnen. Braucht nur FFmpeg, Python ≥ 3.11 und Node.

## 📚 Doku

| | |
|---|---|
| [01 · Architektur](docs/01-architektur.md) | Zeitachse, Datenfluss, Clip-Rezept, Entscheidungen, Speicherbedarf |
| [02 · Streaming-PC](docs/02-streaming-pc.md) | Netzwerk, Software, Windows-Einstellungen |
| [03 · OBS](docs/03-obs.md) | ISO-Szenen, Audio-Spuren, Source Record, Sync, Layout-Presets |
| [04 · Mac Mini](docs/04-mac-mini.md) | Installation, Geheimnisse, Synology, Whisper-Modelle, Erreichbarkeit |
| [05 · Stream Deck](docs/05-stream-deck.md) | Knopf „Clip das“, Sprachbefehl |
| [06 · Twitch](docs/06-twitch.md) | App, Token, Scopes |
| [07 · DaVinci Resolve](docs/07-resolve.md) | Timeline auf Abruf, Agent-Modus über MCP |
| [08 · Betrieb](docs/08-betrieb.md) | Ein Streamtag, Review, Kosten, Befehle, Fehlersuche |
| [09 · Design](docs/09-design.md) | Farben, Schrift, Untertitel-Stil (ueLights-Design) |
| [10 · Roadmap](docs/10-roadmap.md) | Upload zu TikTok/Reels/Shorts, Best-of, Face-Tracking … |

## 🗂️ Repo

```
director/     Python-Dienst: Aufnahme-Index, Whisper, Signale, Claude, Render, QA, Resolve, API  (+ Tests)
dashboard/    Web-Oberfläche: React + Vite im ueLights-Design (Live, Review, Feed, Editor, Archiv, Setup)
config/       Beispiel-Konfiguration, MediaMTX, launchd-Dienste, .env-Vorlage
obs/          Sync-Clip und Szenenplan für OBS
scripts/      Installation Mac Mini, Update, Kiosk, Schriften
docs/         Einrichtung und Betrieb
```

## 🛠️ Entwicklung

```bash
cd director && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest                          # Unit- und End-to-End-Tests mit synthetischen Segmenten (FFmpeg nötig)
cd ../dashboard && npm ci && npm run dev  # Dashboard mit Proxy auf CLIPIT_URL (Standard http://127.0.0.1:8080)
```

> [!IMPORTANT]
> Geheimnisse (API-Keys, Tokens, Passwörter) gehören nach `~/ClipIt/.env` – nie ins Repo.

<p align="center"><br><img src="docs/assets/app-icon.svg" width="48" alt=""><br><sub>Du streamst. ClipIt schneidet.</sub></p>
