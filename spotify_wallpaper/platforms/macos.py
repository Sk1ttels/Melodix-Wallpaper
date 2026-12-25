"""macOS: Spotify через AppleScript, вікно на рівні робочого столу через AppKit."""
import asyncio
import plistlib
import time
from pathlib import Path

import AppKit
import objc
import Quartz

from . import launch_command

NATIVE_CLICKS = True
CAN_LIKE = False
CAN_ACCENT = False

SEP = "\x1f"
INFO_SCRIPT = '''
if application "Spotify" is not running then return ""
set d to (ASCII character 31)
tell application "Spotify"
    if player state is stopped then return ""
    set t to current track
    return (player state as text) & d & (name of t) & d & (artist of t) & d & ((round (player position * 1000)) as text) & d & ((duration of t) as text) & d & (artwork url of t)
end tell
'''


async def _osascript(script):
    proc = await asyncio.create_subprocess_exec(
        "/usr/bin/osascript", "-e", script,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await proc.communicate()
    except asyncio.CancelledError:
        proc.kill()
        raise
    if proc.returncode:
        raise RuntimeError(err.decode(errors="replace").strip())
    return out.decode("utf-8").rstrip("\n")


class Media:
    """osascript повільний, тому опитуємо раз на секунду й домальовуємо позицію самі."""

    def __init__(self):
        self.info, self.stamp = None, 0.0

    async def get_info(self):
        # Без цієї перевірки AppleScript падає там, де Spotify не встановлено
        if not AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.spotify.client"):
            self.info, self.stamp = None, 0.0
            return None
        if time.monotonic() - self.stamp >= 1.0:
            raw = await _osascript(INFO_SCRIPT)
            self.stamp = time.monotonic()
            parts = raw.split(SEP)
            self.info = None if len(parts) != 6 else {
                "playing": parts[0] == "playing",
                "title": parts[1],
                "artist": parts[2],
                "position": _num(parts[3]) / 1000,
                "duration": _num(parts[4]) / 1000,
                "art": parts[5],
            }
        if not self.info:
            return None
        info = dict(self.info)
        if info["playing"]:
            info["position"] += time.monotonic() - self.stamp
        if info["duration"]:
            info["position"] = min(info["position"], info["duration"])
        info["position"] = round(info["position"], 3)
        return info

    async def control(self, action, pos):
        command = {"toggle": "playpause", "next": "next track", "prev": "previous track",
                   "seek": f"set player position to {int(pos)}"}.get(action)
        if command:
            await _osascript(f'if application "Spotify" is running then tell application "Spotify" to {command}')
            self.stamp = 0.0


def _num(text):
    return float(text.replace(",", "."))  # десяткова кома в деяких локалях


def prepare():
    pass


def set_window_flags(window):
    pass


def attach(window, rect):
    window.setGeometry(rect)
    view = objc.objc_object(c_void_p=int(window.winId()))
    ns = view.window()
    ns.setLevel_(Quartz.CGWindowLevelForKey(Quartz.kCGDesktopWindowLevelKey))
    ns.setCollectionBehavior_(
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
        | AppKit.NSWindowCollectionBehaviorStationary
        | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
    AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)


def mouse_pressed():
    return bool(AppKit.NSEvent.pressedMouseButtons() & 1)


def _frontmost():
    return AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()


def desktop_focused(window):
    app = _frontmost()
    return app is not None and app.bundleIdentifier() == "com.apple.finder"


def fullscreen_active():
    app = _frontmost()
    if app is None or app.bundleIdentifier() == "com.apple.finder":
        return False
    screen = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size
    windows = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
    return any(w["kCGWindowOwnerPID"] == app.processIdentifier() and w["kCGWindowLayer"] == 0
               and w["kCGWindowBounds"]["Width"] >= screen.width and w["kCGWindowBounds"]["Height"] >= screen.height
               for w in windows or [])


def is_covered(window):
    ns = objc.objc_object(c_void_p=int(window.winId())).window()
    return ns is not None and not ns.occlusionState() & AppKit.NSWindowOcclusionStateVisible


AGENT = Path.home() / "Library" / "LaunchAgents" / "io.github.sk1ttels.spotifywallpaper.plist"


def is_autostart():
    return AGENT.exists()


def set_autostart(enabled):
    if not enabled:
        AGENT.unlink(missing_ok=True)
        return
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps({
        "Label": AGENT.stem, "ProgramArguments": launch_command(), "RunAtLoad": True}))
