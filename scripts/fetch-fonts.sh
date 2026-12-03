#!/bin/bash
# Lädt die Untertitel-Schrift Space Grotesk Bold (SIL Open Font License) nach, falls sie fehlt.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)/director/src/clipit/assets/fonts"
mkdir -p "$DIR"
curl -fsSL -o "$DIR/SpaceGrotesk-Bold.ttf" https://raw.githubusercontent.com/floriankarsten/space-grotesk/master/fonts/ttf/static/SpaceGrotesk-Bold.ttf
echo "Schrift liegt in $DIR"
