# ClipIt

Automatische Hochkant-Clips (9:16) aus dem eigenen Twitch-Stream – live während des Streams,
mit Untertiteln im TikTok-Stil, Review per Dashboard und DaVinci Resolve auf Abruf.

```
Streaming-PC (OBS, RTX 5080)                    Mac Mini (M-Serie)                               Synology
┌──────────────────────────┐   2,5 GbE / RTMP   ┌─────────────────────────────────────────┐      ┌─────────┐
│ Programm  ──► Twitch     │                    │ MediaMTX  ─► 10-s-Segmente pro Spur      │      │ Archiv  │
│ ISO Facecam ─────────────┼──────────────────► │ ClipIt-Director                          │ ───► │ pro Tag │
│ ISO Game    ─────────────┼──────────────────► │   Whisper (MLX) · Signale · Claude       │      └─────────┘
│ ISO Gäste (nur Audio) ───┼──────────────────► │   FFmpeg-Render · QA · Push              │
│ obs-websocket ◄──────────┼──── Szenen, Sync ──│ Dashboard :8080 (Kiosk, iPhone, MacBook) │
└──────────────────────────┘                    │ DaVinci Resolve Studio (auf Abruf)       │
        Stream Deck ── HTTP ──────────────────► └─────────────────────────────────────────┘
```

## Was ClipIt tut

1. **Aufnahme**: OBS schickt Facecam, Game und Discord-Gäste als getrennte ISO-Spuren (Plugin *Source Record*)
   per RTMP an MediaMTX auf dem Mac Mini. MediaMTX schreibt 10-Sekunden-Segmente; der Dateiname ist die Startzeit.
2. **Sync**: Beim Streamstart spielt OBS einen Blitz mit Piepton in alle ISO-Szenen. ClipIt misst den Versatz der Spuren.
3. **Transkript**: Whisper (MLX) transkribiert dein Mic und die Gäste live, Segment für Segment, mit Wortzeiten.
4. **Signale**: Lautstärke-Spitzen, Chat-Rate, Subs/Bits/Raids, Szenenwechsel, Zuschauer-Clips.
5. **Auslöser**: Stream-Deck-Knopf, Sprachbefehl „Clip das“, Zuschauer-Clips, Knopf im Dashboard.
6. **Auswahl**: Claude sucht alle paar Minuten Momente (Hook, 20–45 s, max. 60 s) und baut zu jedem Auslöser einen Clip.
7. **Render**: FFmpeg schneidet 9:16 (Facecam oben/Game unten oder nur Facecam), Cold Open, Untertitel wortweise, −14 LUFS.
8. **Prüfung**: Länge, Schwarzbild, Stille, Lautheit, optional Sichtprüfung (private Daten im Bild?).
9. **Review**: Du entscheidest immer selbst – im Kiosk am Mac Mini, im Wisch-Feed am iPhone oder im Editor am MacBook.
   Freigegebene Clips landen in „Bereit zum Posten“. Ablehnungsgründe fließen in die nächste Auswahl ein.
10. **Endabgleich**: Nach dem Stream sauberes Transkript (großes Modell) und eine zweite Auswahl über den ganzen Stream.
11. **Archiv**: Sind alle Clips eines Tages entschieden, wandert alles mit Prüfsumme auf die Synology.
12. **Resolve**: „In Resolve öffnen“ baut die Timeline mit getrennten Spuren für Feinschnitt.

## Repo

| Ordner | Inhalt |
|---|---|
| `director/` | Python-Dienst (FastAPI, Worker, Whisper, Claude, FFmpeg, Resolve) mit Tests |
| `dashboard/` | Web-Oberfläche (React, Vite, ueLights-Design) |
| `config/` | Beispiel-Konfiguration, MediaMTX, launchd-Dienste, `.env`-Vorlage |
| `obs/` | Szenenplan und Einstellungen für OBS (Text, zum Nachbauen) |
| `scripts/` | Installation Mac Mini, Update, Kiosk, Schriften |
| `docs/` | Einrichtung Schritt für Schritt und Betrieb |

## Schnellstart

1. Mac Mini: [docs/04-mac-mini.md](docs/04-mac-mini.md) – im Kern `scripts/install-macmini.sh`
2. Streaming-PC und OBS: [docs/02-streaming-pc.md](docs/02-streaming-pc.md), [docs/03-obs.md](docs/03-obs.md)
3. Twitch-App und Token: [docs/06-twitch.md](docs/06-twitch.md)
4. Stream Deck: [docs/05-stream-deck.md](docs/05-stream-deck.md)
5. DaVinci Resolve: [docs/07-resolve.md](docs/07-resolve.md)
6. Täglicher Betrieb und Fehlersuche: [docs/08-betrieb.md](docs/08-betrieb.md)

Architektur und Entscheidungen: [docs/01-architektur.md](docs/01-architektur.md) · Design: [docs/09-design.md](docs/09-design.md) ·
Was noch kommt: [docs/10-roadmap.md](docs/10-roadmap.md)

## Entwicklung

```bash
cd director && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest                         # Unit- und End-to-End-Tests mit synthetischen Segmenten
cd ../dashboard && npm ci && npm run dev # Dashboard mit Proxy auf CLIPIT_URL (Standard 127.0.0.1:8080)
```

Geheimnisse (API-Keys, Tokens, Passwörter) gehören in `~/ClipIt/.env`, nie ins Repo.
