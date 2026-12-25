#!/usr/bin/env bash
# Збирає release/SpotifyWallpaper-Linux-x86_64.AppImage з dist/SpotifyWallpaper
# Використання: packaging/build_linux.sh шлях/до/appimagetool
set -euo pipefail
tool=$(realpath "$1")
cd "$(dirname "$0")/.."
appdir=$(mktemp -d)
trap 'rm -rf "$appdir"' EXIT
mkdir -p release "$appdir/usr/lib"
cp -a dist/SpotifyWallpaper "$appdir/usr/lib/"
cp packaging/spotify-wallpaper.desktop "$appdir/"
cp packaging/icon.png "$appdir/spotify-wallpaper.png"
cat > "$appdir/AppRun" <<'RUN'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/usr/lib/SpotifyWallpaper/SpotifyWallpaper" "$@"
RUN
chmod 755 "$appdir" "$appdir/AppRun"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream "$appdir" release/SpotifyWallpaper-Linux-x86_64.AppImage
