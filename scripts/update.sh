#!/bin/bash
# Aktualisiert ClipIt aus dem Git-Repo und startet den Dienst neu.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
git -C "$REPO" pull --ff-only
"$HOME/ClipIt/venv/bin/pip" install -q -e "$REPO/director[mlx]"
(cd "$REPO/dashboard" && npm ci --silent && npm run build --silent)
launchctl kickstart -k "gui/$UID/de.uemedia.clipit"
echo "ClipIt aktualisiert."
