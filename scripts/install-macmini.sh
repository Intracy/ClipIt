#!/bin/bash
# Einrichtung des Mac Mini für ClipIt. Mehrfach ausführbar (überschreibt keine eigenen Einstellungen).
#   git clone https://github.com/Intracy/ClipIt.git ~/ClipIt-src && ~/ClipIt-src/scripts/install-macmini.sh
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="$HOME/ClipIt"
say() { printf '\n\033[1;35m▸ %s\033[0m\n' "$*"; }

# Python von python.org statt Homebrew: fest signiert (Python Software Foundation), daher bleibt die
# macOS-Freigabe „Lokales Netzwerk“ (nötig für OBS) auch nach Updates bestehen. Homebrew-Python ist nur
# ad-hoc signiert – nach jedem Update blockiert macOS den Dienst mit „[Errno 65] No route to host“.
PY_VERSION="3.13.17"
PY_MINOR="${PY_VERSION%.*}"
PY_FW="/Library/Frameworks/Python.framework/Versions/$PY_MINOR"
PY="$PY_FW/bin/python$PY_MINOR"

say "Homebrew-Pakete"
command -v brew >/dev/null || { echo "Homebrew fehlt: https://brew.sh"; exit 1; }
# ffmpeg-full statt ffmpeg: nur die volle Variante kann Untertitel einbrennen (libass). keg-only, ClipIt findet es selbst.
brew install ffmpeg-full mediamtx node macmon >/dev/null

say "Python $PY_MINOR von python.org"
if [ ! -x "$PY" ]; then
  PKG="$(mktemp -d)/python-$PY_VERSION-macos11.pkg"
  curl -fsSL -o "$PKG" "https://www.python.org/ftp/python/$PY_VERSION/python-$PY_VERSION-macos11.pkg"
  pkgutil --check-signature "$PKG" | grep -q "Developer ID Installer: Python Software Foundation (BMM5U3QVKW)" \
    || { echo "Signatur des Python-Installers stimmt nicht – Abbruch."; exit 1; }
  sudo installer -pkg "$PKG" -target /
  rm -f "$PKG"
fi

say "Ordner unter $HOME_DIR"
mkdir -p "$HOME_DIR"/{recordings,work,clips,bereit-zum-posten,logs}

say "Python-Umgebung"
# Ein venv mit anderem Python (z. B. altes Homebrew-venv) wird als venv.alt-<Datum> gesichert und neu angelegt.
if [ -d "$HOME_DIR/venv" ] && ! grep -q "^executable = $PY_FW/" "$HOME_DIR/venv/pyvenv.cfg" 2>/dev/null; then
  BACKUP="$HOME_DIR/venv.alt-$(date +%Y%m%d-%H%M%S)"
  echo "  vorhandenes venv nutzt ein anderes Python – gesichert als $BACKUP"
  mv "$HOME_DIR/venv" "$BACKUP"
fi
[ -d "$HOME_DIR/venv" ] || "$PY" -m venv "$HOME_DIR/venv"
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
  1. Dashboard öffnen:   http://$IP:8080   (PIN 2468)
  2. Setup:              PIN ändern, API-Key, Twitch, Empfangs-Passwort eintragen → Speichern
  3. OBS:                unter Setup die Szenensammlung herunterladen und importieren (docs/03-obs.md)
  4. macOS-Abfrage „Python … lokales Netzwerk“ mit Erlauben bestätigen
     (sonst erreicht ClipIt OBS nicht: Systemeinstellungen → Datenschutz & Sicherheit → Lokales Netzwerk)
MSG
