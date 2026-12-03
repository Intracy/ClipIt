# Stream Deck: „Clip das“

Ein Knopf markiert den Moment. ClipIt wartet, bis 30 s danach aufgezeichnet und transkribiert sind, lässt Claude
Anfang und Ende der Situation suchen (bis zu 90 s rückwärts) und rendert den Clip. Gleichzeitig setzt ClipIt
einen Stream-Marker auf Twitch.

## Knopf einrichten

1. Aktion **System → Website** auf eine Taste ziehen.
2. URL: `http://192.168.1.50:8080/api/trigger/deck?key=<trigger_key>`
3. **„Im Hintergrund GET-Anfrage“** (bzw. *Access in background*) aktivieren – sonst öffnet sich ein Browserfenster.
4. Symbol: ✂︎ oder das ClipIt-Logo (`dashboard/public/icon.svg`).

Optional eine Notiz mitgeben (erscheint als Grund im Review): `…/api/trigger/deck?key=…&note=Boss%20besiegt`

## Weitere Knöpfe

| Zweck | URL |
|---|---|
| Moment markieren | `/api/trigger/deck?key=…` |
| Review am Zweitmonitor öffnen | *System → Website* (nicht im Hintergrund): `http://192.168.1.50:8080/#/review` |
| Stream manuell als beendet markieren | Multi-Action mit *Website* (POST geht nicht über die Website-Aktion) – stattdessen im Dashboard unter *Archiv → Beenden* |

## Sprachbefehl statt Knopf

Sag **„Clip das“** (oder „Clip that“, „Das muss ein Clip werden“). ClipIt erkennt das im Live-Transkript deines Mics,
mit 20 s Sperrzeit gegen Doppelauslösung. Weitere Phrasen in `clipit.toml` unter `[transcribe] voice_phrases`.
Die Erkennung kommt etwa 10–15 s verzögert an (Segmentlänge + Transkription); das ist egal, weil der Zeitpunkt
aus dem Transkript stammt, nicht aus dem Eingang der Meldung.
