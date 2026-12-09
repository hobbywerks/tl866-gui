#!/usr/bin/env bash
# Adds tl866-gui to the KDE / desktop application menu (no sudo).
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/tl866-gui.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=TL866 Programmer
Comment=Read, verify and test chips with the TL866 (minipro)
Exec=$DIR/run.sh
Icon=media-flash
Terminal=false
Categories=Development;Electronics;
DESK
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
echo "Added 'TL866 Programmer' to the application menu."
