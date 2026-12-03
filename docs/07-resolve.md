# DaVinci Resolve auf Abruf

Der normale Weg ist der automatische FFmpeg-Render. Für Feinschnitt gibt es im Review und im Editor **„In Resolve öffnen“**.

## Was passiert

1. ClipIt schneidet die Abschnitte des Clips (Cold Open, Hauptteil) pro Spur als ProRes 422 LT heraus
   und legt die Untertitel als ProRes-4444-Ebene mit Alphakanal daneben (`~/ClipIt/work/<stream>/<clip>/resolve/`).
2. `build_timeline.py` verbindet sich mit dem laufenden Resolve Studio, öffnet/erstellt das Projekt **ClipIt**,
   legt einen Ordner im Media Pool und eine 1080×1920-Timeline an:

| Spur | Inhalt |
|---|---|
| V1 | Game (zugeschnitten, unten) |
| V2 | Facecam (zugeschnitten, oben bzw. Vollbild) |
| V3 | Untertitel mit Alpha |
| A1 / A2 / A3 | Mic / Game (abgesenkt) / Gäste |

Zuschnitt und Position stehen als normale Inspector-Werte (Zoom, Position, Beschneiden) auf den Clips – alles bleibt änderbar.
Marker zeigen, wo Cold Open und Hauptteil beginnen. Eine SRT-Datei liegt zusätzlich im Media Pool.

## Voraussetzungen

- **DaVinci Resolve Studio** (die externe Skriptsteuerung gibt es nur in Studio).
- *DaVinci Resolve → Einstellungen → System → Allgemein → Externe Skriptsteuerung*: **Lokal**.
- Resolve muss laufen (ClipIt startet es nicht selbst, damit es nicht ungefragt Rechenzeit belegt).

## Agent-Modus (optional)

Statt des festen Skripts kann ein Claude-Agent die Timeline über einen Resolve-MCP bauen – sinnvoll für Sonderwünsche
(z. B. Zoom auf den Hook). In `clipit.toml`:

```toml
[resolve]
mode = "agent"
mcp_command = "<Startbefehl deines Resolve-MCP-Servers>"
```

und `~/ClipIt/venv/bin/pip install -e '~/ClipIt-src/director[agent]'`. Der Agent bekommt Manifest und Referenzskript.

## Zurück in ClipIt

Exportierst du aus Resolve, landet die Datei standardmäßig neben dem Manifest (`<clip>_resolve.mp4`). Mit
`clipit resolve <clip-id> --render` rendert ClipIt die unveränderte Timeline direkt über Resolve.
Clips, die schon in Resolve geöffnet wurden, tragen im Review die Markierung „In Resolve geöffnet“.
