"""Windows: системна медіасесія (SMTC), вікно за іконками робочого столу (WorkerW)."""
import ctypes
import datetime
import os
import subprocess
import time
import winreg
from pathlib import Path

import win32api
import win32con
import win32gui
import win32process
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
from winrt.windows.storage.streams import DataReader

from ..state import log
from . import launch_command

NATIVE_CLICKS = True
CAN_LIKE = True
CAN_ACCENT = True

SYSTEM_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
    "Windows.UI.Core.CoreWindow", "TopLevelWindowForOverflowXamlIsland",
}


class Media:
    async def _session(self):
        manager = await MediaManager.request_async()
        return next((s for s in manager.get_sessions() if "spotify" in s.source_app_user_model_id.lower()), None)

    async def get_info(self):
        session = await self._session()
        if not session:
            return None
        props = await session.try_get_media_properties_async()
        timeline = session.get_timeline_properties()
        playing = session.get_playback_info().playback_status == 4
        position = timeline.position.total_seconds()
        duration = timeline.end_time.total_seconds()
        if playing and timeline.last_updated_time:
            delta = (datetime.datetime.now(datetime.timezone.utc) - timeline.last_updated_time).total_seconds()
            if 0 <= delta < 600:
                position += delta
        if duration > 0:
            position = min(duration, max(0.0, position))
        thumb = props.thumbnail

        async def read_art():
            stream = await thumb.open_read_async()
            if not stream.size:
                return b""
            reader = DataReader(stream)
            await reader.load_async(stream.size)
            buf = bytearray(stream.size)
            reader.read_bytes(buf)
            return bytes(buf)

        return {
            "playing": playing,
            "title": props.title or "",
            "artist": props.artist or "",
            "position": round(position, 3),
            "duration": round(duration, 3),
            "art": read_art if thumb else None,
        }

    async def control(self, action, pos):
        session = await self._session()
        if not session:
            return
        if action == "toggle":
            await session.try_toggle_play_pause_async()
        elif action == "next":
            await session.try_skip_next_async()
        elif action == "prev":
            await session.try_skip_previous_async()
        elif action == "seek":
            await session.try_change_playback_position_async(int(pos * 10_000_000))


def prepare():
    pass


def set_window_flags(window):
    pass


def _find_desktop_parent():
    """Повертає (батьківське вікно, вікно іконок у ньому або 0)."""
    progman = win32gui.FindWindow("Progman", None)
    if not progman:
        return 0, 0
    win32gui.SendMessageTimeout(progman, 0x052C, 0, 0, win32con.SMTO_NORMAL, 1000)
    # Windows 11 24H2+: іконки лишаються прямо в Progman, шпалери мають бути під ними
    icons = win32gui.FindWindowEx(progman, 0, "SHELLDLL_DefView", None)
    if icons and win32gui.FindWindowEx(progman, 0, "WorkerW", None):
        return progman, icons
    found = []

    def visit(hwnd, _):
        if win32gui.FindWindowEx(hwnd, 0, "SHELLDLL_DefView", None):
            worker = win32gui.FindWindowEx(0, hwnd, "WorkerW", None)
            if worker:
                found.append(worker)

    win32gui.EnumWindows(visit, None)
    return (found[0] if found else 0), 0


def attach(window, rect):
    hwnd = int(window.winId())
    metric = win32api.GetSystemMetrics
    vx, vy = metric(76), metric(77)
    if window.multi_monitor:
        x, y, w, h = vx, vy, metric(78), metric(79)
    else:
        x, y, w, h = 0, 0, metric(0), metric(1)

    parent, icons = _find_desktop_parent()
    after = win32con.HWND_BOTTOM
    if parent:
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, (style & ~win32con.WS_POPUP) | win32con.WS_CHILD)
        if icons:
            ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex | win32con.WS_EX_LAYERED)
            win32gui.SetLayeredWindowAttributes(hwnd, 0, 255, win32con.LWA_ALPHA)
            after = icons
        win32gui.SetParent(hwnd, parent)
        x, y = x - vx, y - vy  # координати відносно робочого столу всіх моніторів
    else:
        log.warning("WorkerW не знайдено, вікно лишається під іншими вікнами")
    win32gui.SetWindowPos(hwnd, after, x, y, w, h, win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW)


def mouse_pressed():
    return bool(win32api.GetAsyncKeyState(0x01) & 0x8000)


def desktop_focused(window):
    fg = win32gui.GetForegroundWindow()
    return bool(fg) and (fg == int(window.winId()) or win32gui.GetClassName(fg) in ("Progman", "WorkerW"))


def fullscreen_active():
    fg = win32gui.GetForegroundWindow()
    if not fg or not win32gui.IsWindowVisible(fg) or not win32gui.GetWindowText(fg) \
            or win32gui.GetClassName(fg) in SYSTEM_CLASSES:
        return False
    if win32process.GetWindowThreadProcessId(fg)[1] == os.getpid():
        return False
    left, top, right, bottom = win32gui.GetWindowRect(fg)
    return right - left >= win32api.GetSystemMetrics(0) and bottom - top >= win32api.GetSystemMetrics(1)


def is_covered(window):
    """Чи закритий кожен монітор зі шпалерами розгорнутим або повноекранним вікном."""
    covered = set()
    cloaked = ctypes.c_int()

    def visit(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd) or win32gui.GetClassName(hwnd) in SYSTEM_CLASSES:
            return
        if win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & (win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT):
            return  # напівпрозорі оверлеї нічого не закривають
        # Приховані UWP-вікна та вікна з інших віртуальних столів
        ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(hwnd), 14, ctypes.byref(cloaked), 4)
        if cloaked.value:
            return
        monitor = int(win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST))
        left, top, right, bottom = win32api.GetMonitorInfo(monitor)["Work"]
        rect = win32gui.GetWindowRect(hwnd)
        if rect[0] <= left and rect[1] <= top and rect[2] >= right and rect[3] >= bottom:
            covered.add(monitor)

    win32gui.EnumWindows(visit, None)
    if window.multi_monitor:
        needed = {int(m[0]) for m in win32api.EnumDisplayMonitors()}
    else:
        needed = {int(win32api.MonitorFromPoint((0, 0), win32con.MONITOR_DEFAULTTOPRIMARY))}
    return needed <= covered


def like():
    """Alt+Shift+B у вікні Spotify: іншого способу без входу в акаунт немає."""
    import psutil
    found = []

    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) \
                and "Chrome_WidgetWin" in win32gui.GetClassName(hwnd):
            try:
                if psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower() == "spotify.exe":
                    found.append(hwnd)
            except psutil.Error:
                pass

    win32gui.EnumWindows(visit, None)
    if not found:
        return
    previous = win32gui.GetForegroundWindow()
    win32gui.ShowWindow(found[-1], win32con.SW_RESTORE)
    win32gui.SetForegroundWindow(found[-1])
    time.sleep(0.08)
    keys = (0x12, 0x10, 0x42)
    for key in keys:
        win32api.keybd_event(key, 0, 0, 0)
    time.sleep(0.03)
    for key in reversed(keys):
        win32api.keybd_event(key, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.05)
    if previous and previous != found[-1]:
        win32gui.SetForegroundWindow(previous)


def set_accent(r, g, b):
    abgr = (0xFF << 24) | (b << 16) | (g << 8) | r
    values = {
        r"Software\Microsoft\Windows\DWM": ("AccentColor", "ColorizationColor"),
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent": ("AccentColorMenu",),
    }
    for path, names in values.items():
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            for name in names:
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, abgr)
    ctypes.windll.user32.SendNotifyMessageW(0xFFFF, 0x0320, ctypes.c_size_t(abgr), 1)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "MelodixWallpaper"


def _old_shortcut():
    return Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup\SpotifyLiveWallpaper.lnk"


def is_autostart():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
            return True
    except FileNotFoundError:
        return False


def set_autostart(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command()))
            _old_shortcut().unlink(missing_ok=True)  # ярлик старої версії запустив би другу копію
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
