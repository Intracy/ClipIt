# OBS-Bausteine

- `clipit-sync.mp4` – Sync-Medienquelle (3 s Schwarz, bei 1,0 s weißer Blitz mit 100 ms Piepton bei 1 kHz).
  Auf den Streaming-PC kopieren und als Medienquelle **„ClipIt Sync“** in alle ISO-Szenen einfügen.
  Neu erzeugen: `clipit sync-clip <datei>`.
- Szenen, Audio-Spuren und Source-Record-Filter: [docs/03-obs.md](../docs/03-obs.md)

## Szenenplan (Kurzfassung)

| Szene | Inhalt | Source Record | Audio-Spur | Ziel |
|---|---|---|---|---|
| ISO Facecam | Kamera, ClipIt Sync | Stream Mode: Streaming, 1080p60, NVENC H.264 20 Mbit/s, Keyframe 1 s | 2 (Mic) | `rtmp://<mac>:1935` · Key `facecam?user=clipit&pass=…` |
| ISO Game | Game Capture, ClipIt Sync | 1440p60 oder 1080p60, 40 Mbit/s, Keyframe 1 s | 3 (Game) | Key `game?user=clipit&pass=…` |
| ISO Gäste | (leer), ClipIt Sync | 360p10, 0,5 Mbit/s | 4 (Discord) | Key `guests?user=clipit&pass=…` |

| Audioquelle | Spur 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| Mic | ✔ | ✔ | | |
| Game | ✔ | | ✔ | |
| Discord | ✔ | | | ✔ |
| Musik/Alerts | ✔ | | | |
| ClipIt Sync | | ✔ | ✔ | ✔ |
