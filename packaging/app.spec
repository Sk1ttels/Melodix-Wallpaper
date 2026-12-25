# pyinstaller --noconfirm packaging/app.spec
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
version = re.search(r'"(.+?)"', (root / "spotify_wallpaper/__init__.py").read_text()).group(1)
platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
hidden = [f"spotify_wallpaper.platforms.{platform}"]
if platform == "windows":
    hidden += collect_submodules("winrt")

a = Analysis(
    [str(root / "run.py")],
    pathex=[str(root)],
    datas=[(str(root / "spotify_wallpaper/web"), "spotify_wallpaper/web")] + collect_data_files("soundcard"),
    hiddenimports=hidden,
    excludes=["tkinter", "PyQt5", "PyQt6", "PIL", "matplotlib"],
)
pyz = PYZ(a.pure)
icon = str(root / "packaging" / ("icon.ico" if platform == "windows" else "icon.png"))
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="SpotifyWallpaper", console=False, upx=False,
          icon=None if platform == "linux" else icon)
coll = COLLECT(exe, a.binaries, a.datas, name="SpotifyWallpaper", upx=False)
if platform == "macos":
    app = BUNDLE(
        coll, name="SpotifyWallpaper.app", icon=icon, version=version,
        bundle_identifier="io.github.sk1ttels.spotifywallpaper",
        info_plist={
            "LSUIElement": True,
            "NSHighResolutionCapable": True,
            "NSAppleEventsUsageDescription": "Потрібно, щоб показувати трек зі Spotify та керувати ним.",
            "NSMicrophoneUsageDescription": "Потрібно, щоб візуалізатор чув музику через BlackHole.",
        },
    )
