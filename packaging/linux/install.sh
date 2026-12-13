#!/bin/sh
# Installs OptiScan 135 for the current user. Run it from the unpacked folder.
# Options: --no-udev (skip the scanner access rule), --uninstall.
set -eu

DEST="$HOME/.local/opt/optiscan-135"
APPS="$HOME/.local/share/applications"
DESKTOP="$APPS/optiscan-135.desktop"
ICONS="$HOME/.local/share/icons"
HERE=$(cd "$(dirname "$0")" && pwd)

udev=yes
uninstall=no
for arg in "$@"; do
    case "$arg" in
        --no-udev) udev=no ;;
        --uninstall) uninstall=yes ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [ "$uninstall" = yes ]; then
    rm -rf "$DEST"
    rm -f "$DESKTOP" "$ICONS/optiscan-135.png"
    echo "OptiScan 135 is removed."
    echo "Your scans and settings were left alone."
    echo "To remove the scanner access rule too, run:"
    echo "  sudo rm /etc/udev/rules.d/60-optiscan.rules"
    echo "  sudo udevadm control --reload-rules"
    exit 0
fi

for f in "OptiScan 135" optiscan.png optiscan-135.desktop 60-optiscan.rules; do
    if [ ! -e "$HERE/$f" ]; then
        echo "Missing $f. Run this script from inside the unpacked OptiScan 135 folder." >&2
        exit 1
    fi
done

if [ "$HERE" = "$(cd "$DEST" 2>/dev/null && pwd || true)" ]; then
    echo "The program is already in $DEST: only the menu entry and the rule are written again."
else
    echo "Copying the program to $DEST ..."
    mkdir -p "$(dirname "$DEST")"
    rm -rf "$DEST"
    cp -R "$HERE" "$DEST"
fi
chmod +x "$DEST/OptiScan 135"

mkdir -p "$APPS" "$ICONS"
cp "$HERE/optiscan.png" "$ICONS/optiscan-135.png"
sed "s|@DIR@|$DEST|g" "$HERE/optiscan-135.desktop" > "$DESKTOP"
chmod 644 "$DESKTOP"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" || true

if [ "$udev" = yes ]; then
    echo
    echo "Next, a small rule is copied into /etc/udev/rules.d/. It lets you,"
    echo "as the logged-in user, talk to the scanner without being root."
    echo "Changing /etc needs administrator rights, so sudo will ask for"
    echo "your password now."
    sudo install -m 644 "$HERE/60-optiscan.rules" /etc/udev/rules.d/
    sudo udevadm control --reload-rules
    sudo udevadm trigger
else
    echo "Skipped the scanner access rule (--no-udev)."
    echo "Without it only root can use the scanner."
fi

echo
echo "Done. Start OptiScan 135 from your application menu."
echo "If the scanner was already plugged in, unplug it and plug it in again."
