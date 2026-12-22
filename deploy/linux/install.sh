#!/bin/sh
# Installs (or removes) Scrappy on THIS Linux machine. For a Batocera use deploy/install.sh instead.
#
#   deploy/linux/install.sh                      into ~/.local, no root needed
#   deploy/linux/install.sh --prefix /usr        somewhere else (packages also set DESTDIR)
#   deploy/linux/install.sh --uninstall          remove the program; settings, backups and journal stay
#
# It copies files and nothing else: no download, no package manager. The dependencies come from the distribution
# (README, "Install on a Linux desktop").
set -eu

PREFIX=${HOME:-}/.local
ACTION=install
while [ $# -gt 0 ]; do
    case $1 in
        --prefix) [ $# -ge 2 ] || { echo "--prefix needs a folder" >&2; exit 2; }; PREFIX=$2; shift ;;
        --uninstall) ACTION=uninstall ;;
        -h|--help) sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
    esac
    shift
done
case $PREFIX in
    /*) ;;
    *) echo "The prefix must be a full path starting with /: $PREFIX" >&2; exit 2 ;;
esac
# these end up in a shell script and in a desktop file, which quote differently
case $PREFIX in
    *[!A-Za-z0-9/._+-]*) echo "The prefix may only hold letters, digits and / . _ + -: $PREFIX" >&2; exit 2 ;;
esac

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DEST=${DESTDIR:-}$PREFIX
APP=$DEST/share/scrappy-es
LAUNCHER=$DEST/bin/scrappy
DESKTOP=$DEST/share/applications/scrappy.desktop
ICON=$DEST/share/icons/hicolor/256x256/apps/scrappy.png

# The program folder is replaced as a whole, so check that it is ours before removing it.
if [ -e "$APP" ] && [ ! -f "$APP/scrappy/app.py" ]; then
    echo "$APP exists and is not a Scrappy install; nothing was changed." >&2
    exit 1
fi
if [ -e "$LAUNCHER" ] && ! grep -q 'scrappy\.app' "$LAUNCHER"; then
    echo "$LAUNCHER belongs to another program; nothing was changed." >&2
    exit 1
fi

if [ "$ACTION" = uninstall ]; then
    rm -rf "$APP"
    rm -f "$LAUNCHER" "$DESKTOP" "$ICON"
    echo "Scrappy was removed from $DEST. Its settings, backups and journal are kept."
    exit 0
fi

rm -rf "$APP"
(cd "$ROOT" && find scrappy -type f -name '*.py') | while IFS= read -r file; do
    install -Dm644 "$ROOT/$file" "$APP/$file"
done
install -Dm644 "$ROOT/deploy/icon.png" "$APP/icon.png"
install -Dm644 "$ROOT/deploy/icon.png" "$ICON"
mkdir -p "$DEST/bin" "$DEST/share/applications"
sed "s|@PREFIX@|$PREFIX|g" "$ROOT/deploy/linux/scrappy.in" > "$LAUNCHER"
sed "s|@PREFIX@|$PREFIX|g" "$ROOT/deploy/linux/scrappy.desktop.in" > "$DESKTOP"
chmod 755 "$LAUNCHER"
chmod 644 "$DESKTOP"
echo "Scrappy was installed in $DEST. Start it from the applications menu, or with $PREFIX/bin/scrappy."
