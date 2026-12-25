# pyinstaller --noconfirm packaging/app.spec
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
version = re.search(r'"(.+?)"', (root / "melodix_wallpaper/__init__.py").read_text()).group(1)
platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
hidden = [f"melodix_wallpaper.platforms.{platform}"]
if platform == "windows":
    hidden += collect_submodules("winrt")

a = Analysis(
    [str(root / "run.py")],
    pathex=[str(root)],
    datas=[(str(root / "melodix_wallpaper/web"), "melodix_wallpaper/web")] + collect_data_files("soundcard"),
    hiddenimports=hidden,
    excludes=["tkinter", "PyQt5", "PyQt6", "PIL", "matplotlib"],
)
# Хуки PyInstaller тягнуть увесь QML і всі переклади, а сторінці потрібне лише ядро WebEngine
UNUSED = re.compile(
    r"PySide6/(Qt/)?(qml|translations/(?!(qtbase_(uk|en)|qtwebengine_locales/(uk|en-US))\.))"
    r"|qtwebengine_devtools_resources|plugins/(qmltooling|platforminputcontexts/.*virtualkeyboard)"
    r"|Qt6?(3D|Quick3D|QuickControls2|QuickDialogs2|QuickTemplates2|QuickEffects|QuickShapes|QuickTest|QuickParticles"
    r"|QuickTimeline|QuickVectorImage|Graphs|Charts|DataVis|LabsStyleKit|LabsQmlModels|LabsPlatform|VirtualKeyboard"
    r"|Multimedia|SpatialAudio|Sensors|Location|Scxml|StateMachine|RemoteObjects|Test|TextToSpeech|WebView|Pdf)")


# Ці бібліотеки мають збігатися з відеодрайвером і робочим столом користувача. Копії зі старішої
# системи збірки ламають малювання: з чужою libgbm нова Mesa показує чорний екран.
SYSTEM_LIBS = re.compile(
    r"(^|/)lib(gbm|drm|EGL|GL|GLX|GLdispatch|OpenGL|stdc\+\+|gcc_s|glib-2|gobject-2|gio-2|gmodule-2|gthread-2"
    r"|X11|X11-xcb|xcb|Xau|Xdmcp|xshmfence|xcb-(dri2|dri3|present|sync)|wayland-(client|cursor|egl|server)"
    r"|z|expat|uuid|asound|fontconfig|freetype|fribidi|harfbuzz|graphite2|pixman-1|cairo|cairo-gobject"
    r"|pango[a-z0-9]*-1|thai|datrie|gtk-3|gdk-3|gdk_pixbuf-2|atk-1|atk-bridge-2|atspi|epoxy|rsvg-2|glycin-2|qgtk3)"
    r"[.\d-]*\.so")


def needed(entries):
    result = [e for e in entries if not UNUSED.search(e[0].replace("\\", "/"))]
    if platform == "linux":
        result = [e for e in result if not SYSTEM_LIBS.search(e[0])]
    return result


a.binaries = needed(a.binaries)
a.datas = needed(a.datas)
pyz = PYZ(a.pure)
icon = str(root / "packaging" / ("icon.ico" if platform == "windows" else "icon.png"))
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="MelodixWallpaper", console=False, upx=False,
          icon=None if platform == "linux" else icon)
coll = COLLECT(exe, a.binaries, a.datas, name="MelodixWallpaper", upx=False)
if platform == "macos":
    app = BUNDLE(
        coll, name="MelodixWallpaper.app", icon=icon, version=version,
        bundle_identifier="io.github.sk1ttels.melodixwallpaper",
        info_plist={
            "LSUIElement": True,
            "NSHighResolutionCapable": True,
            "NSAppleEventsUsageDescription": "Потрібно, щоб показувати трек зі Spotify та керувати ним.",
            "NSMicrophoneUsageDescription": "Потрібно, щоб візуалізатор чув музику через BlackHole.",
        },
    )
