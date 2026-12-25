#!/usr/bin/env bash
# Збирає release/MelodixWallpaper-Linux-x86_64.AppImage з dist/MelodixWallpaper
# Використання: packaging/build_linux.sh шлях/до/appimagetool
set -euo pipefail
tool=$(realpath "$1")
cd "$(dirname "$0")/.."
appdir=$(mktemp -d)
trap 'rm -rf "$appdir"' EXIT
mkdir -p release "$appdir/usr/lib"
cp -a dist/MelodixWallpaper "$appdir/usr/lib/"
cp packaging/melodix-wallpaper.desktop "$appdir/"
cp packaging/icon.png "$appdir/melodix-wallpaper.png"
cat > "$appdir/AppRun" <<'RUN'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/usr/lib/MelodixWallpaper/MelodixWallpaper" "$@"
RUN
chmod 755 "$appdir" "$appdir/AppRun"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream "$appdir" release/MelodixWallpaper-Linux-x86_64.AppImage
