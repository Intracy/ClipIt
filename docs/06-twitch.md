# Twitch-Anbindung

ClipIt nutzt Twitch nur lesend plus Stream-Marker: Zuschauer-Clips als Auslöser, Chat-Rate und Events (Subs, Bits, Raids)
als Signale, die Kategorie für das Layout-Preset. Ohne Twitch-Zugang läuft alles andere trotzdem.

## 1. App anlegen

1. <https://dev.twitch.tv/console/apps> → *Register Your Application*
2. Name: `ClipIt`, OAuth-Redirect-URL: `http://localhost:3000`, Kategorie: *Application Integration*, Client-Typ: *Vertraulich*
3. **Client-ID** und **Client-Secret** in `~/ClipIt/.env` eintragen (`TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`).

## 2. Token mit Refresh-Token holen

Am einfachsten mit der Twitch CLI (<https://dev.twitch.tv/docs/cli/>):

```bash
brew install twitchdev/twitch/twitch-cli
twitch configure            # Client-ID und Secret eingeben
twitch token -u -s "channel:manage:broadcast user:read:chat channel:read:subscriptions bits:read"
```

Im Browser mit deinem Streamer-Konto anmelden und zustimmen. Die CLI zeigt *User Access Token* und *Refresh Token*.
Den **Refresh Token** als `TWITCH_REFRESH_TOKEN` in `.env` eintragen. ClipIt holt sich daraus selbst neue Access-Tokens.

| Scope | wofür |
|---|---|
| `channel:manage:broadcast` | Stream-Marker beim Stream-Deck-Knopf |
| `user:read:chat` | Chat-Rate pro Minute (Inhalte werden nicht gespeichert) |
| `channel:read:subscriptions` | Subs als Signal |
| `bits:read` | Bits als Signal |

## 3. In `clipit.toml`

```toml
[twitch]
broadcaster_login = "deinkanal"
poll_clips_s = 60
```

Neu starten, dann zeigt das Dashboard unter *Stream* „Twitch verbunden“.

## 4. Chat-Reaktionen

ClipIt liest den Chat mit (Inhalte werden nicht gespeichert) und ordnet jede Nachricht einer Stimmung zu:

| Stimmung | Beispiele |
|---|---|
| 😂 Lachen | LUL, KEKW, OMEGALUL, ICANT, pepeLaugh, „hahaha“, „xD“, 😂 🤣 💀 |
| 🔥 Wow/Hype | PogChamp, Pog, POGGERS, WOW, OMG, Clap, GG, „krass“, 🔥 🤯 |
| 😬 Spannung | monkaS, monkaW, 😱 👀 |
| 💀 Fail | F, Sadge, NotLikeThis, RIP, 😭 |

Twitch-Emotes erkennt ClipIt direkt, 7TV/BTTV/FFZ-Emotes über ihren Namen im Text. **Eigene Kanal-Emotes** in
`clipit.toml` unter `[chat.emotes]` ergänzen.

Alle 5 Sekunden entstehen daraus Signale, die Claude bei jeder Auswahl sieht (z. B. „Chat LACHT (64 %: KEKW×9)“).
Zusätzlich gibt es einen eigenen **Auslöser**:

- **Ausbruch**: mindestens 3× so viele Nachrichten wie im gleitenden Mittel und mindestens 8 im Fenster, oder
- **Welle**: viele gleichgerichtete Reaktionen (Lachen, Wow …), auch wenn der Chat insgesamt nicht schneller wird.

Der Chat reagiert mit Stream-Latenz plus Reaktionszeit verzögert, deshalb setzt ClipIt den Anker 10 s vor den Ausbruch
und lässt Claude im Transkript die Ursache suchen. Anders als beim Stream-Deck-Knopf darf Claude hier ablehnen, wenn der
Moment als Short nicht trägt; Chat-Clips zählen zum automatischen Budget. Höchstens ein Chat-Auslöser alle 90 s.
Alle Schwellen stehen unter `[chat]` in `clipit.toml`; `trigger = false` macht den Chat zum reinen Signal.
