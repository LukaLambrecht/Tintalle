#!/usr/bin/env bash

# Create a clickable Tintalle icon, on the desktop and in the application menu.
# Clicking it starts the web interface for all devices on the local network,
# i.e. the same as running: ./tintalle.sh -m web --host all
# This opens a terminal window (showing the address and QR code)
# and the web page; close the terminal window to stop Tintalle.
#
# Usage (run once, as the user who will click the icon; works over ssh too):
#   ./install-launcher.sh           create the icon
#   ./install-launcher.sh --remove  remove it again
#
# Note: the icon refers to this directory by its absolute path,
#       so rerun this script if you move the Tintalle directory.

set -euo pipefail

# work from the directory of this script, wherever it is called from
cd "$(dirname "$(readlink -f "$0")")"
TINTALLE_DIR="$PWD"

# where launchers go: the application menu, and the desktop (if there is one)
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
NAME=tintalle.desktop

# optionally remove the launchers
if [[ "${1:-}" == "--remove" ]]; then
    rm -f "${APPS_DIR:?}/$NAME" "${DESKTOP_DIR:?}/$NAME"
    echo "Removed the Tintalle launcher."
    exit 0
fi

# write the launcher file (a standard freedesktop.org .desktop file)
mkdir -p "$APPS_DIR"
cat > "$APPS_DIR/$NAME" <<EOF
[Desktop Entry]
Type=Application
Name=Tintalle
Comment=WLED controller (web interface)
Exec="$TINTALLE_DIR/tintalle.sh" --mode web --host all --scene_configs configs/scenes
Icon=$TINTALLE_DIR/web/static/icon.png
Terminal=true
Categories=AudioVideo;Audio;Player;
EOF
chmod +x "$APPS_DIR/$NAME"
echo "Added Tintalle to the application menu."

# also put a copy on the desktop
# (xdg-user-dir returns the home directory itself if no desktop is configured)
if [[ -d "$DESKTOP_DIR" && "$DESKTOP_DIR" != "$HOME" ]]; then
    cp "$APPS_DIR/$NAME" "$DESKTOP_DIR/$NAME"
    chmod +x "$DESKTOP_DIR/$NAME"
    echo "Added a Tintalle icon to the desktop ($DESKTOP_DIR)."
    # mark it as trusted, so it can be clicked right away
    # (some desktops, e.g. Ubuntu's GNOME, otherwise show it greyed out
    #  until "Allow Launching" is selected in its right-click menu).
    # note: this needs the desktop session, so it may fail over ssh.
    if command -v gio > /dev/null && gio set "$DESKTOP_DIR/$NAME" metadata::trusted true 2> /dev/null; then
        echo "Marked the desktop icon as trusted."
    else
        echo "Could not mark the desktop icon as trusted;"
        echo "if it appears greyed out, right-click it and select \"Allow Launching\"."
    fi
else
    echo "No desktop directory found; Tintalle is only in the application menu."
fi
