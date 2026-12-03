#!/bin/bash
# Einrichtung des Mac Mini für ClipIt. Mehrfach ausführbar (überschreibt keine eigenen Einstellungen).
#   git clone https://github.com/Intracy/ClipIt.git ~/ClipIt-src && ~/ClipIt-src/scripts/install-macmini.sh
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="$HOME/ClipIt"
say() { printf '\n\033[1;35m▸ %s\033[0m\n' "$*"; }

say "Homebrew-Pakete"
command -v brew >/dev/null || { echo "Homebrew fehlt: https://brew.sh"; exit 1; }
brew install ffmpeg mediamtx python@3.12 node macmon >/dev/null

say "Ordner unter $HOME_DIR"
mkdir -p "$HOME_DIR"/{recordings,work,clips,bereit-zum-posten,logs}

say "Python-Umgebung"
[ -d "$HOME_DIR/venv" ] || /opt/homebrew/bin/python3.12 -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/pip" install -q --upgrade pip
"$HOME_DIR/venv/bin/pip" install -q -e "$REPO/director[mlx]"

say "Dashboard bauen"
(cd "$REPO/dashboard" && npm ci --silent && npm run build --silent)

say "Konfiguration"
[ -f "$HOME_DIR/clipit.toml" ] || cp "$REPO/config/clipit.example.toml" "$HOME_DIR/clipit.toml"
[ -f "$HOME_DIR/.env" ] || { cp "$REPO/config/env.example" "$HOME_DIR/.env"; chmod 600 "$HOME_DIR/.env"; }
sed "s#__HOME__#$HOME#g" "$REPO/config/mediamtx/mediamtx.yml" > "$HOME_DIR/mediamtx.yml.neu"
if [ -f "$HOME_DIR/mediamtx.yml" ] && ! cmp -s "$HOME_DIR/mediamtx.yml" "$HOME_DIR/mediamtx.yml.neu"; then
  echo "  mediamtx.yml existiert schon – neue Vorlage liegt daneben als mediamtx.yml.neu"
else
  mv "$HOME_DIR/mediamtx.yml.neu" "$HOME_DIR/mediamtx.yml"
fi

say "Sync-Clip für OBS"
[ -f "$HOME_DIR/clipit-sync.mp4" ] || "$HOME_DIR/venv/bin/clipit" sync-clip "$HOME_DIR/clipit-sync.mp4"

say "Dienste (launchd)"
AGENTS="$HOME/Library/LaunchAgents"
mkdir -p "$AGENTS"
for name in de.uemedia.mediamtx de.uemedia.clipit de.uemedia.clipit-kiosk; do
  sed -e "s#__HOME__#$HOME#g" -e "s#__REPO__#$REPO#g" "$REPO/config/launchd/$name.plist" > "$AGENTS/$name.plist"
  launchctl bootout "gui/$UID/$name" 2>/dev/null || true
  launchctl bootstrap "gui/$UID" "$AGENTS/$name.plist"
done

say "Energie: Mac Mini nie schlafen lassen, nach Stromausfall starten"
sudo pmset -a sleep 0 disksleep 0 autorestart 1 || echo "  (übersprungen)"

say "Prüfung"
sleep 3
"$HOME_DIR/venv/bin/clipit" doctor || true
IP=$(ipconfig getifaddr en0 || echo "<mac-mini-ip>")
cat <<MSG

Fertig. Nächste Schritte:
  1. Geheimnisse eintragen:   open -e $HOME_DIR/.env
  2. Einstellungen prüfen:    open -e $HOME_DIR/clipit.toml   (PIN, trigger_key, public_host = $IP)
  3. MediaMTX-Passwort setzen: $HOME_DIR/mediamtx.yml (authInternalUsers → clipit)
  4. Neu starten:             launchctl kickstart -k gui/\$UID/de.uemedia.clipit
  5. Dashboard:               http://$IP:8080
  6. OBS einrichten:          docs/03-obs.md
MSG
