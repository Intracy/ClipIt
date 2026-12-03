# Design

Das Dashboard übernimmt das Design von **ueLights**: Material 3, nur dunkel, Schwarz mit violettem Raster,
Violett und Cyan als Leuchtfarben. Die Datei `dashboard/src/theme.css` ist identisch mit der aus ueLights,
`dashboard/src/clipit.css` ergänzt nur ClipIt-Bausteine (Kacheln, Clip-Karten, Feed, Trimmleiste).

## Farben

| Rolle | Wert | Einsatz |
|---|---|---|
| Hintergrund | `#07060b` + Raster `rgba(183,148,255,.045)` 32 px | Seite |
| Fläche | `#13101c` / hoch `#1b1727` / höher `#241f33` | Karten, Dialoge |
| Primär | `#b794ff` (auf `#22004f`) | Hauptaktionen, aktives Untertitel-Wort |
| Sekundär | `#3de0e8` | Fortschritt, aktive Navigation, Gäste im Untertitel |
| Live | `#ff5a3c` | Live-Badge, Auslöser-Marker |
| Warnung | `#ffd166` | QA-Hinweise, hohe Auslastung |
| OK | `#7cf29c` | verbunden, freigegeben |
| Text | `#ece8f5`, gedämpft `#b3abc8` | Kontrast ≥ 6:1 auf allen Flächen |

## Schrift

- Überschriften und Untertitel im Clip: **Space Grotesk** (Untertitel: Bold, 72 px, Großbuchstaben, 7 px Kontur)
- Fließtext: **Inter**
- Zahlen, Zeiten, Labels: **JetBrains Mono** (Labels in Versalien mit 1,5 px Laufweite)
- Icons: **Material Symbols Rounded**

## Untertitel im Clip

Bis zu drei Wörter stehen gleichzeitig in der Bildmitte (im Split auf der Naht zwischen Facecam und Game).
Das gerade gesprochene Wort leuchtet violett und springt kurz an (112 % → 100 % in 90 ms).
Gäste bekommen Cyan, Gelb oder Grün. Der Hook steht in den ersten 2,5 s als violette Box oben.

## Navigation

| Gerät | Muster |
|---|---|
| Mac Mini (Kiosk), MacBook | Navigation Rail links, Live als Startseite |
| iPhone | Navigation Bar unten; Feed im Vollbild ohne Leisten |

Seiten: **Live** · **Review** (Raster + Dialog) · **Feed** (Wischen) · **Editor** · **Archiv** · **Setup**.
