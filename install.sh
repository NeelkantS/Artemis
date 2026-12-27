#!/bin/bash
# Installs Artemis for the current user, running from this folder. No root needed.
#   ./install.sh           install or update
#   ./install.sh remove    uninstall
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
unit=$HOME/.config/systemd/user/artemis.service
bus=$data/dbus-1/services/local.artemis.App.service
script=$data/kwin/scripts/artemis
name_file=$HOME/.config/artemis/name

kwin() { busctl --user call org.kde.KWin "$@" >/dev/null; }

if [ "${1:-}" = remove ]; then
    systemctl --user disable --now artemis.service || true
    kwriteconfig6 --file kwinrc --group Plugins --key artemisEnabled --delete
    kwin /Scripting org.kde.kwin.Scripting unloadScript s artemis || true
    rm -rf "$unit" "$bus" "$script"
    systemctl --user daemon-reload
    echo "Artemis is removed. You can delete $here and $(dirname "$name_file") if you no longer want them."
    exit
elif [ $# -gt 0 ]; then
    echo "Usage: ./install.sh [remove]" >&2
    exit 2
fi

missing=()
for tool in busctl gtk-launch kwriteconfig6 notify-send pw-play systemd-run wl-paste; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
command -v claude >/dev/null || [ -x "$HOME/.local/bin/claude" ] || missing+=("claude (Claude Code: https://claude.com/claude-code)")
/usr/bin/python3 - 2>/dev/null <<'PY' || missing+=("Python 3.10+ with PyGObject, GTK 4 and gtk4-layer-shell")
import ctypes, sys
assert sys.version_info >= (3, 10)
ctypes.CDLL("libgtk4-layer-shell.so.0")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk4LayerShell
PY
if [ ${#missing[@]} -gt 0 ]; then
    echo "Please install these first (package names are in README.md):" >&2
    printf '  - %s\n' "${missing[@]}" >&2
    exit 1
fi
if [ "${XDG_SESSION_TYPE:-}" != wayland ] || [[ "${XDG_CURRENT_DESKTOP:-}" != *KDE* ]]; then
    echo "Artemis needs KDE Plasma 6 on Wayland. Log in to that session and run this again." >&2
    exit 1
fi
command -v localsearch >/dev/null || echo "Note: without 'localsearch', Artemis finds files by name only."

if [ -t 0 ] && [ ! -e "$name_file" ]; then
    read -rp "What should Artemis call you? (Enter to skip) " name
    mkdir -p "$(dirname "$name_file")"
    printf '%s\n' "$name" > "$name_file"
fi

mkdir -p "$(dirname "$unit")" "$(dirname "$bus")" "$script"
cat > "$unit" <<EOF
[Unit]
Description=Artemis popup helper
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=dbus
BusName=local.artemis.App
ExecStart=/usr/bin/python3 "$here/artemis.py"
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
EOF
# Lets the shortcut start Artemis if it is not running.
cat > "$bus" <<EOF
[D-BUS Service]
Name=local.artemis.App
Exec=/bin/false
SystemdService=artemis.service
EOF
cp -r "$here/kwin/." "$script/"
systemctl --user daemon-reload
busctl --user call org.freedesktop.DBus / org.freedesktop.DBus ReloadConfig
systemctl --user enable artemis.service
systemctl --user restart artemis.service
kwriteconfig6 --file kwinrc --group Plugins --key artemisEnabled true
kwin /Scripting org.kde.kwin.Scripting unloadScript s artemis || true
kwin /KWin org.kde.KWin reconfigure
echo "Artemis is ready: press Meta+Shift+Space. Keep this folder where it is; if you move it, run install.sh again."
