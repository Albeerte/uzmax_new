#!/usr/bin/env bash
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE="${1:?Use rpi5-ai-hat or jetson-orin-nano}"
case "$PROFILE" in rpi5-ai-hat|jetson-orin-nano) ;; *) exit 1;; esac
APPS_DIR="$HOME/.local/share/applications"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
mkdir -p "$APPS_DIR" "$DESKTOP_DIR"
chmod +x "$ROBOT_ROOT/deploy/offline/kiosk.sh"
ENTRY="[Desktop Entry]
Type=Application
Name=UZMAX Offline
Comment=Lokal robot va ovozli suhbat
Exec=\"$ROBOT_ROOT/deploy/offline/kiosk.sh\" $PROFILE
Icon=$ROBOT_ROOT/scripts/rpi/uzmax.svg
Terminal=false
Categories=Utility;"
printf '%s\n' "$ENTRY" > "$APPS_DIR/uzmax-offline.desktop"
cp "$APPS_DIR/uzmax-offline.desktop" "$DESKTOP_DIR/uzmax-offline.desktop"
chmod +x "$DESKTOP_DIR/uzmax-offline.desktop"
gio set "$DESKTOP_DIR/uzmax-offline.desktop" metadata::trusted true 2>/dev/null || true
echo 'UZMAX Offline desktop icon created'
