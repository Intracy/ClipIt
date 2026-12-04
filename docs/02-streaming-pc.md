# Streaming-PC einrichten (Windows, RTX 5080)

Der Streaming-PC macht nur zwei Dinge zusätzlich zum normalen Stream: Er kodiert die ISO-Spuren mit NVENC
und schickt sie per RTMP an den Mac Mini. Die RTX 5080 hat mehrere NVENC-Einheiten; Stream plus zwei
ISO-Spuren laufen parallel, ohne das Spiel spürbar zu bremsen.

## 1. Netzwerk

| Einstellung | Wert |
|---|---|
| Verbindung | Kabel, 2,5 GbE, gleicher Switch wie der Mac Mini |
| IP | fest, z. B. `192.168.1.20` (am Router reservieren) – im Dashboard unter *Setup → Streaming-PC* eintragen oder per „Im Netzwerk suchen“ finden lassen |
| Mac Mini | fest, z. B. `192.168.1.50` |
| Windows-Netzwerkprofil | „Privat“ |
| Energiesparen der Netzwerkkarte | Geräte-Manager → Netzwerkadapter → Eigenschaften → Energieverwaltung: „Computer kann das Gerät ausschalten“ **aus**; Erweitert: *Energy Efficient Ethernet* **aus** |

Test: `ping 192.168.1.50` und nach der Mac-Einrichtung `Test-NetConnection 192.168.1.50 -Port 1935` in PowerShell.

Bandbreite: Facecam 20 Mbit/s + Game 40 Mbit/s + Gäste < 1 Mbit/s ≈ 61 Mbit/s – das sind etwa 2,5 % der Leitung.
Der Twitch-Upload läuft weiter über den Router ins Internet und wird nicht berührt.

## 2. Software

1. **OBS Studio** ≥ 31 (getestet mit 31/32).
2. **Source Record** von Exeldro: <https://obsproject.com/forum/resources/source-record.1285/> – Installer ausführen.
3. **obs-websocket** ist in OBS eingebaut: *Werkzeuge → WebSocket-Server-Einstellungen* → aktivieren, Port 4455,
   Authentifizierung an, Passwort setzen. Das Passwort kommt auf dem Mac in `~/ClipIt/.env` als `OBS_WEBSOCKET_PASSWORD`.
4. **Elgato Stream Deck**-Software (Knopf „Clip das“, siehe [05-stream-deck.md](05-stream-deck.md)).
5. NVIDIA-Treiber aktuell (Studio- oder Game-Ready, ≥ 570 für die 50er-Serie).

## 3. Windows-Feinheiten

- *Einstellungen → System → Anzeige → Grafik → Standard-Grafikeinstellungen*: Hardwarebeschleunigte GPU-Planung **an**.
- OBS als Administrator starten (OBS priorisiert sich dann gegenüber dem Spiel; verhindert Encoder-Überlast).
- Spiel-Modus von Windows **an** lassen.
- Firewall: OBS braucht ausgehend nichts Besonderes; eingehend nur für obs-websocket (Port 4455) aus dem LAN.
  Beim ersten Start von OBS die Windows-Frage für „Private Netzwerke“ erlauben.

## 4. Mac Mini als Ziel

Die genaue OBS-Konfiguration (Szenen, Audio-Spuren, Source-Record-Filter) steht in [03-obs.md](03-obs.md).
Die Zieladressen sind:

```
Server: rtmp://192.168.1.50:1935
Key:    facecam?user=clipit&pass=<Passwort aus mediamtx.yml>
        game?user=clipit&pass=<…>
        guests?user=clipit&pass=<…>
```

Alternative SRT (z. B. für HEVC): Server `srt://192.168.1.50:8890?streamid=publish:facecam:clipit:<Passwort>&pkt_size=1316`, Key leer.
