# Roadmap

## Umgesetzt (v0.1)

- ISO-Aufnahme über Source Record → MediaMTX, Segment-Index, Sync-Messung
- Live-Transkript (MLX-Whisper), Endfassung mit großem Modell
- Signale: Lautheit, Chat-Rate, Subs/Bits/Raids, Szenen, Zuschauer-Clips
- Auslöser: Stream Deck (mit Twitch-Marker), Sprachbefehl, Zuschauer-Clips, Chat-Ausbrüche (Emote-Stimmung), Dashboard
- Auswahl mit Claude (live, Momente, Endabgleich), Duplikate, Budget, Lernen aus Entscheidungen
- 9:16-Render mit Split/Facecam/Game, Cold Open, wortweisen Untertiteln, −14 LUFS
- QA inkl. optionaler Sichtprüfung auf private Daten
- Dashboard: Live, Review, iPhone-Feed, Editor, Archiv, Setup – PIN-geschützt, Kiosk
- „Bereit zum Posten“-Ordner, Push über ntfy, Tagesarchiv mit SHA-256 auf die Synology
- DaVinci Resolve auf Abruf (Skript-API oder Claude-Agent über MCP)

## Als Nächstes

| Thema | Idee |
|---|---|
| Upload | TikTok (Content Posting API), Instagram Reels (Graph API), YouTube Shorts (Data API) – Freigabe bleibt bei dir, ClipIt plant und lädt hoch. Platz dafür: Status `published`, Ordner „Bereit zum Posten“. |
| Best of | Wochen-Zusammenschnitt aus freigegebenen Clips in 16:9 (Game groß, Facecam als Bild im Bild) und 9:16. |
| Facecam-Tracking | Gesicht per Apple Vision verfolgen und den Ausschnitt mitführen (heute: feste Presets, in Resolve „Smart Reframe“). |
| Varianten | Zu jedem Clip zwei Hook-Varianten rendern und im Review wählen. |
| Telegram | Zweiter Push-Kanal mit Vorschauvideo und Freigabe-Knöpfen direkt im Chat. |
| Lernkurve | Score-Kalibrierung aus deinen Entscheidungen (Anteil freigegeben je Score-Bereich) im Dashboard anzeigen. |
