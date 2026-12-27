#!/usr/bin/env bash
# Install Capri Render ke folder user (tanpa sudo, tanpa ubah file sistem).
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/share/capri-render"
APPS="$HOME/.local/share/applications"
mkdir -p "$DEST" "$APPS"
cp "$SRC/capri_render.py" "$SRC/README.md" "$SRC/contoh-manifest.json" "$DEST/"
sed "s|/home/zareva|$HOME|" "$SRC/capri-render.desktop" > "$APPS/capri-render.desktop"
echo "Capri Render terpasang di $DEST"
echo "Shortcut menu: $APPS/capri-render.desktop"
echo "Jalankan dari menu aplikasi, atau: python3 $DEST/capri_render.py"
