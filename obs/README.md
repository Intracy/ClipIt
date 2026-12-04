# OBS-Bausteine

| Datei | Import in OBS |
|---|---|
| `ClipIt-Szenen-1080p.json` / `-1440p.json` | *Szenensammlung → Importieren* |
| `ClipIt-Profil-1080p/` / `-1440p/` | *Profil → Importieren* (Ordner wählen) |
| `clipit-sync.mp4` | nach `C:\ClipIt\` kopieren, wird von der Quelle „ClipIt Sync“ genutzt |

Die Dateien hier enthalten Platzhalter (Mac `192.168.1.50`, Passwort `BITTE-AENDERN`). Mit deinen Werten erzeugen:
`clipit obs-scenes --mac <ip> --password <pw> --canvas 1080|1440`. Schritt für Schritt: [docs/03-obs.md](../docs/03-obs.md#0-schnellweg-fertige-szenensammlung-und-profil-importieren).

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
