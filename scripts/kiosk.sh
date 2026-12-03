#!/bin/bash
# Öffnet das Dashboard nach der Anmeldung im Vollbild auf dem Mac Mini (Kiosk).
# Chrome bevorzugt (echter Kiosk-Modus), sonst Safari im Vollbild.
URL="http://127.0.0.1:8080/"
for i in $(seq 1 60); do curl -fs "$URL/api/health" >/dev/null && break; sleep 2; done
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if [ -x "$CHROME" ]; then
  exec "$CHROME" --kiosk --app="$URL" --user-data-dir="$HOME/ClipIt/kiosk-profile" \
    --no-first-run --disable-session-crashed-bubble --noerrdialogs --autoplay-policy=no-user-gesture-required
fi
open -a Safari "$URL"
sleep 3
osascript -e 'tell application "Safari" to activate' -e 'tell application "System Events" to keystroke "f" using {control down, command down}'
