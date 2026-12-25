import asyncio
import base64
import ctypes
from ctypes import wintypes
import datetime
import math
import os
import re
import sys
import threading
import time
import winreg
import aiohttp
from aiohttp import web
import webview
import win32api
import win32con
import win32gui
import win32process
from PIL import Image, ImageDraw
import pystray
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
from winrt.windows.storage.streams import DataReader

WALLPAPER_PORT = 8768
WALLPAPER_HOST = "127.0.0.1"

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
    BUNDLE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_DIR = BASE_DIR

CUSTOM_LYRICS_DIR = os.path.join(BASE_DIR, "custom_lyrics")
os.makedirs(CUSTOM_LYRICS_DIR, exist_ok=True)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

VIRTUAL_X = ctypes.windll.user32.GetSystemMetrics(76)
VIRTUAL_Y = ctypes.windll.user32.GetSystemMetrics(77)
VIRTUAL_W = ctypes.windll.user32.GetSystemMetrics(78)
VIRTUAL_H = ctypes.windll.user32.GetSystemMetrics(79)
PRIMARY_W = ctypes.windll.user32.GetSystemMetrics(0)
PRIMARY_H = ctypes.windll.user32.GetSystemMetrics(1)

if VIRTUAL_W <= 0 or VIRTUAL_H <= 0:
    VIRTUAL_X, VIRTUAL_Y, VIRTUAL_W, VIRTUAL_H = 0, 0, PRIMARY_W, PRIMARY_H

os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--disable-frame-rate-limit --disable-gpu-vsync"

APP_STATE = {
    "manual_pause": False,
    "smart_pause_enabled": False,
    "smart_paused": False,
    "multi_monitor": False,
    "snow_enabled": True,
    "frost_enabled": True,
    "particles_enabled": True,
    "ring_enabled": True,
    "auto_night": True,
    "accent_sync": False,
    "pomodoro_active": False,
    "pomodoro_end": 0.0,
    "pomodoro_mode": "work",
    "tap_sync_mode": False,
    "weather_text": "Київ • ...",
    "bass": 0.0,
    "kick": 0.0,
    "spectrum": [0.0] * 32,
    "cursor": [0.5, 0.5],
    "mouse_down": False,
    "click_burst": None,
    "cpu_load": 0,
    "reset_offset_flag": False,
    "running": True,
    "hwnd": 0,
    "cached_track_id": "",
    "cached_cover": "",
}


def get_startup_shortcut_path():
    startup_dir = os.path.join(
        os.environ.get("APPDATA", ""),
        r"Microsoft\Windows\Start Menu\Programs\Startup",
    )
    return os.path.join(startup_dir, "SpotifyLiveWallpaper.lnk")


def is_autostart_enabled():
    return os.path.exists(get_startup_shortcut_path())


def toggle_autostart(icon, item):
    shortcut_path = get_startup_shortcut_path()
    if os.path.exists(shortcut_path):
        try:
            os.remove(shortcut_path)
        except Exception:
            pass
    else:
        try:
            import win32com.client

            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(shortcut_path)
            if getattr(sys, "frozen", False):
                shortcut.Targetpath = sys.executable
                shortcut.WorkingDirectory = BASE_DIR
            else:
                vbs_path = os.path.join(BASE_DIR, "start_wallpaper.vbs")
                if os.path.exists(vbs_path):
                    shortcut.Targetpath = "wscript.exe"
                    shortcut.Arguments = f'"{vbs_path}"'
                else:
                    pyw = sys.executable.replace("python.exe", "pythonw.exe")
                    shortcut.Targetpath = pyw
                    shortcut.Arguments = f'"{os.path.join(BASE_DIR, "desktop_wallpaper.py")}"'
                shortcut.WorkingDirectory = BASE_DIR
            shortcut.save()
        except Exception:
            pass


def create_tray_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(29, 185, 84, 255))
    draw.arc((16, 20, 48, 36), start=200, end=340, fill=(10, 10, 14, 255), width=4)
    draw.arc((19, 28, 45, 42), start=200, end=340, fill=(10, 10, 14, 255), width=4)
    draw.arc((22, 36, 42, 48), start=200, end=340, fill=(10, 10, 14, 255), width=3)
    return img


def apply_window_geometry():
    hwnd = APP_STATE["hwnd"]
    if not hwnd or not win32gui.IsWindow(hwnd):
        return
    if APP_STATE["multi_monitor"]:
        win32gui.SetWindowPos(
            hwnd,
            win32con.HWND_BOTTOM,
            VIRTUAL_X,
            VIRTUAL_Y,
            VIRTUAL_W,
            VIRTUAL_H,
            win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
        )
    else:
        win32gui.SetWindowPos(
            hwnd,
            win32con.HWND_BOTTOM,
            0,
            0,
            PRIMARY_W,
            PRIMARY_H,
            win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
        )


def on_toggle_pause(icon, item):
    APP_STATE["manual_pause"] = not APP_STATE["manual_pause"]


def on_toggle_smart_pause(icon, item):
    APP_STATE["smart_pause_enabled"] = not APP_STATE["smart_pause_enabled"]
    if not APP_STATE["smart_pause_enabled"]:
        APP_STATE["smart_paused"] = False


def on_toggle_multimonitor(icon, item):
    APP_STATE["multi_monitor"] = not APP_STATE["multi_monitor"]
    apply_window_geometry()


def on_toggle_snow(icon, item):
    APP_STATE["snow_enabled"] = not APP_STATE["snow_enabled"]


def on_toggle_frost(icon, item):
    APP_STATE["frost_enabled"] = not APP_STATE["frost_enabled"]


def on_toggle_particles(icon, item):
    APP_STATE["particles_enabled"] = not APP_STATE["particles_enabled"]


def on_toggle_ring(icon, item):
    APP_STATE["ring_enabled"] = not APP_STATE["ring_enabled"]


def on_toggle_night(icon, item):
    APP_STATE["auto_night"] = not APP_STATE["auto_night"]


def on_toggle_accent(icon, item):
    APP_STATE["accent_sync"] = not APP_STATE["accent_sync"]


def on_toggle_pomodoro(icon, item):
    if APP_STATE["pomodoro_active"]:
        APP_STATE["pomodoro_active"] = False
    else:
        APP_STATE["pomodoro_active"] = True
        APP_STATE["pomodoro_mode"] = "work"
        APP_STATE["pomodoro_end"] = time.time() + 25 * 60


def on_toggle_tapsync(icon, item):
    APP_STATE["tap_sync_mode"] = not APP_STATE["tap_sync_mode"]


def on_reset_offset(icon, item):
    APP_STATE["reset_offset_flag"] = True


def on_exit(icon, item):
    APP_STATE["running"] = False
    try:
        icon.visible = False
        icon.stop()
    except Exception:
        pass
    os._exit(0)


def run_tray():
    menu = pystray.Menu(
        pystray.MenuItem("Пауза анімації", on_toggle_pause, checked=lambda item: APP_STATE["manual_pause"]),
        pystray.MenuItem("Автопауза в іграх (Smart Mode)", on_toggle_smart_pause, checked=lambda item: APP_STATE["smart_pause_enabled"]),
        pystray.MenuItem("Розтягнути на всі монітори", on_toggle_multimonitor, checked=lambda item: APP_STATE["multi_monitor"]),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Зимовий сніг та замети", on_toggle_snow, checked=lambda item: APP_STATE["snow_enabled"]),
        pystray.MenuItem("Замерзле скло по краях (іній)", on_toggle_frost, checked=lambda item: APP_STATE["frost_enabled"]),
        pystray.MenuItem("Аудіо-частинки на фоні", on_toggle_particles, checked=lambda item: APP_STATE["particles_enabled"]),
        pystray.MenuItem("Бас-кільце навколо тексту", on_toggle_ring, checked=lambda item: APP_STATE["ring_enabled"]),
        pystray.MenuItem("Автоматичний нічний режим", on_toggle_night, checked=lambda item: APP_STATE["auto_night"]),
        pystray.MenuItem("Колір панелі Windows під обкладинку", on_toggle_accent, checked=lambda item: APP_STATE["accent_sync"]),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Pomodoro таймер (25 / 5 хв)", on_toggle_pomodoro, checked=lambda item: APP_STATE["pomodoro_active"]),
        pystray.MenuItem("Редактор таймінгу тексту (Пробіл)", on_toggle_tapsync, checked=lambda item: APP_STATE["tap_sync_mode"]),
        pystray.MenuItem("Скинути зсув тексту (0.00с)", on_reset_offset),
        pystray.MenuItem("Запускати разом із Windows", toggle_autostart, checked=lambda item: is_autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Вихід", on_exit),
    )
    icon = pystray.Icon("SpotifyWallpaper", create_tray_image(), "Spotify Live Wallpaper (200Hz)", menu)
    icon.run()


def apply_windows_accent_color(r, g, b):
    if not APP_STATE["accent_sync"]:
        return
    try:
        abgr = (0xFF << 24) | (int(b) << 16) | (int(g) << 8) | int(r)
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM", 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, "AccentColor", 0, winreg.REG_DWORD, abgr)
        winreg.SetValueEx(key, "ColorizationColor", 0, winreg.REG_DWORD, abgr)
        winreg.CloseKey(key)

        key2 = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent",
            0,
            winreg.KEY_SET_VALUE,
        )
        winreg.SetValueEx(key2, "AccentColorMenu", 0, winreg.REG_DWORD, abgr)
        winreg.CloseKey(key2)

        ctypes.windll.user32.SendNotifyMessageW(0xFFFF, 0x0320, abgr, 1)
    except Exception:
        pass


async def handle_accent(request):
    try:
        r = int(request.query.get("r", "255"))
        g = int(request.query.get("g", "190"))
        b = int(request.query.get("b", "118"))
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, apply_windows_accent_color, r, g, b)
    except Exception:
        pass
    return web.json_response({"ok": True}, headers={"Access-Control-Allow-Origin": "*"})


def monitor_weather():
    while APP_STATE["running"]:
        try:
            url = "https://api.open-meteo.com/v1/forecast?latitude=50.4501&longitude=30.5234&current_weather=true"
            r = requests.get(url, timeout=6)
            if r.status_code == 200:
                cw = r.json().get("current_weather", {})
                temp = cw.get("temperature")
                code = cw.get("weathercode", 0)
                if temp is not None:
                    sign = "+" if temp > 0 else ""
                    icon_str = "☀"
                    if code in (1, 2, 3):
                        icon_str = "⛅"
                    elif code in (45, 48):
                        icon_str = "🌫"
                    elif code in (51, 53, 55, 61, 63, 65, 80, 81, 82):
                        icon_str = "🌧"
                    elif code in (71, 73, 75, 77, 85, 86):
                        icon_str = "❄"
                    elif code in (95, 96, 99):
                        icon_str = "⛈"
                    APP_STATE["weather_text"] = f"Київ {icon_str} {sign}{round(temp)}°C"
        except Exception:
            pass
        for _ in range(180):
            if not APP_STATE["running"]:
                return
            time.sleep(10)


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


def _ft_to_int(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def monitor_system_and_cursor():
    idle_prev, kern_prev, user_prev = FILETIME(), FILETIME(), FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle_prev), ctypes.byref(kern_prev), ctypes.byref(user_prev))
    tick = 0
    prev_lmb = False

    while APP_STATE["running"]:
        try:
            cx, cy = win32api.GetCursorPos()
            nx = max(0.0, min(1.0, cx / max(1, PRIMARY_W)))
            ny = max(0.0, min(1.0, cy / max(1, PRIMARY_H)))
            APP_STATE["cursor"] = [round(nx, 3), round(ny, 3)]

            lmb = bool(win32api.GetAsyncKeyState(0x01) & 0x8000)
            APP_STATE["mouse_down"] = lmb

            if lmb and not prev_lmb:
                fg = win32gui.GetForegroundWindow()
                cls = win32gui.GetClassName(fg) if fg else ""
                if cls in ("Progman", "WorkerW") or fg == APP_STATE["hwnd"]:
                    APP_STATE["click_burst"] = [round(nx, 3), round(ny, 3), round(time.time(), 3)]
            prev_lmb = lmb
        except Exception:
            pass

        tick += 1
        if tick >= 15:
            tick = 0
            try:
                idle_cur, kern_cur, user_cur = FILETIME(), FILETIME(), FILETIME()
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle_cur), ctypes.byref(kern_cur), ctypes.byref(user_cur))
                d_idle = _ft_to_int(idle_cur) - _ft_to_int(idle_prev)
                d_kern = _ft_to_int(kern_cur) - _ft_to_int(kern_prev)
                d_user = _ft_to_int(user_cur) - _ft_to_int(user_prev)
                total = d_kern + d_user
                if total > 0:
                    cpu = int(max(0, min(100, round((total - d_idle) * 100.0 / total))))
                    APP_STATE["cpu_load"] = cpu
                idle_prev, kern_prev, user_prev = idle_cur, kern_cur, user_cur
            except Exception:
                pass

        time.sleep(0.05)


def monitor_fullscreen_apps():
    system_classes = {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "Windows.UI.Core.CoreWindow",
        "TopLevelWindowForOverflowXamlIsland",
    }
    while APP_STATE["running"]:
        if not APP_STATE["smart_pause_enabled"]:
            APP_STATE["smart_paused"] = False
            time.sleep(0.8)
            continue
        try:
            fg_hwnd = win32gui.GetForegroundWindow()
            if fg_hwnd and fg_hwnd != APP_STATE["hwnd"] and win32gui.IsWindowVisible(fg_hwnd):
                cls_name = win32gui.GetClassName(fg_hwnd)
                title = win32gui.GetWindowText(fg_hwnd)
                if cls_name not in system_classes and title:
                    rect = win32gui.GetWindowRect(fg_hwnd)
                    w = rect[2] - rect[0]
                    h = rect[3] - rect[1]
                    APP_STATE["smart_paused"] = w >= PRIMARY_W and h >= PRIMARY_H
                else:
                    APP_STATE["smart_paused"] = False
            else:
                APP_STATE["smart_paused"] = False
        except Exception:
            APP_STATE["smart_paused"] = False
        time.sleep(0.8)


def monitor_audio_spectrum():
    try:
        ctypes.windll.ole32.CoInitialize(None)
        import numpy as np
        import soundcard as sc
        import warnings

        warnings.filterwarnings("ignore")

        speaker = sc.default_speaker()
        mic = sc.get_microphone(id=str(speaker.id), include_loopback=True)
        samplerate = 44100
        blocksize = 1024
        num_bars = 32
        freq_edges = np.geomspace(35, 14000, num_bars + 1)

        with mic.recorder(samplerate=samplerate, channels=1, blocksize=blocksize) as rec:
            smooth_bass = 0.0
            smooth_kick = 0.0
            bass_history = [1.0] * 45
            hist_idx = 0
            smooth_bars = np.zeros(num_bars)
            freqs = np.fft.rfftfreq(blocksize, 1.0 / samplerate)
            window = np.hanning(blocksize)

            while APP_STATE["running"]:
                if APP_STATE["manual_pause"] or APP_STATE["smart_paused"]:
                    APP_STATE["bass"] = 0.0
                    APP_STATE["kick"] = 0.0
                    APP_STATE["spectrum"] = [0.0] * num_bars
                    time.sleep(0.25)
                    continue

                data = rec.record(numframes=blocksize)
                if data is None or len(data) == 0:
                    continue

                mono = data[:, 0]
                if len(mono) != blocksize:
                    continue

                fft = np.abs(np.fft.rfft(mono * window))
                sub_mask = (freqs >= 35) & (freqs <= 120)
                raw_sub = float(np.percentile(fft[sub_mask], 85)) if np.any(sub_mask) else 0.0

                bass_history[hist_idx] = max(0.25, raw_sub)
                hist_idx = (hist_idx + 1) % len(bass_history)

                avg_sub = sum(bass_history) / len(bass_history)
                peak_sub = max(bass_history)

                norm_bass = min(1.0, max(0.0, (raw_sub / (peak_sub * 0.92 + 0.05)) ** 1.35))
                ratio = raw_sub / (avg_sub + 0.05)
                raw_kick = min(1.0, max(0.0, (ratio - 1.15) * 1.45)) if raw_sub > 0.35 else 0.0

                if norm_bass > smooth_bass:
                    smooth_bass = smooth_bass * 0.15 + norm_bass * 0.85
                else:
                    smooth_bass = smooth_bass * 0.72 + norm_bass * 0.28

                if raw_kick > smooth_kick:
                    smooth_kick = raw_kick
                else:
                    smooth_kick *= 0.65

                cur_bars = np.zeros(num_bars)
                scale_ref = max(1.2, peak_sub * 0.85)
                for b in range(num_bars):
                    mask = (freqs >= freq_edges[b]) & (freqs < freq_edges[b + 1])
                    if np.any(mask):
                        val = float(np.mean(fft[mask]))
                        boost = 1.0 + (b / num_bars) * 2.8
                        cur_bars[b] = min(1.0, (val * boost) / scale_ref)

                smooth_bars = np.maximum(cur_bars, smooth_bars * 0.68)

                APP_STATE["bass"] = round(smooth_bass, 3)
                APP_STATE["kick"] = round(smooth_kick, 3)
                APP_STATE["spectrum"] = [round(float(x), 2) for x in smooth_bars]
    except Exception:
        APP_STATE["bass"] = 0.0
        APP_STATE["kick"] = 0.0
        APP_STATE["spectrum"] = [0.0] * 32


def remove_from_taskbar(hwnd):
    try:
        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        CLSID_TaskbarList = GUID(0x56FDF344, 0xFD6D, 0x11D0, (0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90))
        IID_ITaskbarList = GUID(0x56FDF342, 0xFD6D, 0x11D0, (0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90))

        ctypes.windll.ole32.CoInitialize(None)
        ptr = ctypes.c_void_p()
        hr = ctypes.windll.ole32.CoCreateInstance(
            ctypes.byref(CLSID_TaskbarList),
            None,
            1,
            ctypes.byref(IID_ITaskbarList),
            ctypes.byref(ptr),
        )
        if hr == 0 and ptr.value:
            vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            hr_init = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(vtbl[3])
            delete_tab = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, wintypes.HWND)(vtbl[5])
            hr_init(ptr)
            delete_tab(ptr, hwnd)
    except Exception:
        pass


async def get_spotify_session():
    sessions = await MediaManager.request_async()
    for s in sessions.get_sessions():
        if "spotify" in s.source_app_user_model_id.lower():
            return s
    return None


async def get_spotify_info():
    target_session = await get_spotify_session()
    if not target_session:
        return {"active": False, "playing": False}

    info = await target_session.try_get_media_properties_async()
    playback = target_session.get_playback_info()
    timeline = target_session.get_timeline_properties()

    is_playing = playback.playback_status == 4
    base_pos = timeline.position.total_seconds()
    duration = timeline.end_time.total_seconds()

    real_pos = base_pos
    if is_playing and timeline.last_updated_time:
        try:
            now_utc = datetime.datetime.now(datetime.timezone.utc)
            delta = (now_utc - timeline.last_updated_time).total_seconds()
            if 0 <= delta < 600:
                real_pos = base_pos + delta
        except Exception:
            pass

    if duration > 0:
        real_pos = min(duration, max(0.0, real_pos))

    title = info.title or ""
    artist = info.artist or ""
    track_id = f"{artist} - {title}"

    if track_id != APP_STATE["cached_track_id"]:
        APP_STATE["cached_track_id"] = track_id
        APP_STATE["cached_cover"] = ""
        if info.thumbnail:
            try:
                stream = await info.thumbnail.open_read_async()
                size = stream.size
                if size > 0:
                    reader = DataReader(stream)
                    await reader.load_async(size)
                    buf = bytearray(size)
                    reader.read_bytes(buf)
                    APP_STATE["cached_cover"] = "data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")
            except Exception:
                pass

    return {
        "active": bool(title),
        "playing": is_playing,
        "title": title,
        "artist": artist,
        "position": round(real_pos, 3),
        "duration": round(duration, 3),
        "cover": APP_STATE["cached_cover"],
    }


def send_like_to_spotify():
    try:
        spotify_hwnd = 0

        def enum_cb(hwnd, _):
            nonlocal spotify_hwnd
            if win32gui.IsWindowVisible(hwnd):
                cls = win32gui.GetClassName(hwnd)
                title = win32gui.GetWindowText(hwnd)
                if "Chrome_WidgetWin" in cls and title:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    hproc = ctypes.windll.kernel32.OpenProcess(0x0400 | 0x0010, False, pid)
                    if hproc:
                        buf = ctypes.create_unicode_buffer(260)
                        ctypes.windll.psapi.GetModuleBaseNameW(hproc, None, buf, 260)
                        ctypes.windll.kernel32.CloseHandle(hproc)
                        if buf.value.lower() == "spotify.exe":
                            spotify_hwnd = hwnd

        win32gui.EnumWindows(enum_cb, None)
        if spotify_hwnd:
            prev_fg = win32gui.GetForegroundWindow()
            win32gui.ShowWindow(spotify_hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(spotify_hwnd)
            time.sleep(0.08)
            win32api.keybd_event(0x12, 0, 0, 0)
            win32api.keybd_event(0x10, 0, 0, 0)
            win32api.keybd_event(0x42, 0, 0, 0)
            time.sleep(0.03)
            win32api.keybd_event(0x42, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(0x10, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(0x12, 0, win32con.KEYEVENTF_KEYUP, 0)
            time.sleep(0.05)
            if prev_fg and prev_fg != spotify_hwnd:
                try:
                    win32gui.SetForegroundWindow(prev_fg)
                except Exception:
                    pass
    except Exception:
        pass


async def handle_control(request):
    action = request.query.get("action", "")
    try:
        if action == "like":
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, send_like_to_spotify)
            return web.json_response({"ok": True}, headers={"Access-Control-Allow-Origin": "*"})

        session = await get_spotify_session()
        if session:
            if action == "toggle":
                await session.try_toggle_play_pause_async()
            elif action == "next":
                await session.try_skip_next_async()
            elif action == "prev":
                await session.try_skip_previous_async()
            elif action == "seek":
                sec = float(request.query.get("pos", "0"))
                ticks = int(max(0, sec) * 10_000_000)
                await session.try_change_playback_position_async(ticks)
    except Exception:
        pass
    return web.json_response({"ok": True}, headers={"Access-Control-Allow-Origin": "*"})


def get_custom_lrc_path(title, artist):
    safe = re.sub(r'[\\/*?:"<>|]', "", f"{artist} - {title}").strip()
    return os.path.join(CUSTOM_LYRICS_DIR, f"{safe}.lrc")


def search_lyrics_backend(title, artist, duration):
    custom_path = get_custom_lrc_path(title, artist)
    if os.path.exists(custom_path):
        try:
            with open(custom_path, "r", encoding="utf-8") as f:
                lrc_data = f.read()
            if lrc_data.strip():
                return {"synced": lrc_data, "plain": ""}
        except Exception:
            pass

    clean_title = re.sub(r"\(.*?\)|\[.*?\]", "", title).strip()
    main_artist = artist.split(",")[0].strip()

    queries = [
        f"https://lrclib.net/api/get?track_name={aiohttp.helpers.quote(title)}&artist_name={aiohttp.helpers.quote(artist)}&duration={int(duration)}",
        f"https://lrclib.net/api/search?track_name={aiohttp.helpers.quote(title)}&artist_name={aiohttp.helpers.quote(artist)}",
        f"https://lrclib.net/api/search?track_name={aiohttp.helpers.quote(clean_title)}&artist_name={aiohttp.helpers.quote(main_artist)}",
        f"https://lrclib.net/api/search?q={aiohttp.helpers.quote(main_artist + ' ' + clean_title)}",
    ]

    for url in queries:
        try:
            timeout = aiohttp.ClientTimeout(total=4)
            async def _fetch():
                async with aiohttp.ClientSession(timeout=timeout) as sess:
                    async with sess.get(url) as resp:
                        if resp.status != 200:
                            return None
                        return await resp.json()

            loop = asyncio.new_event_loop()
            try:
                data = loop.run_until_complete(_fetch())
            finally:
                loop.close()

            if not data:
                continue
            items = [data] if isinstance(data, dict) else data
            if not items:
                continue

            synced = [x for x in items if x.get("syncedLyrics") and len(x["syncedLyrics"].splitlines()) >= 4]
            if synced:
                if duration > 0:
                    synced.sort(key=lambda x: (abs((x.get("duration") or duration) - duration), -len(x["syncedLyrics"])))
                return {"synced": synced[0]["syncedLyrics"], "plain": synced[0].get("plainLyrics", "")}

            plain = next((x for x in items if x.get("plainLyrics")), None)
            if plain:
                return {"synced": "", "plain": plain["plainLyrics"]}
        except Exception:
            pass

    return {"synced": "", "plain": ""}


async def handle_save_lrc(request):
    try:
        payload = await request.json()
        title = payload.get("title", "")
        artist = payload.get("artist", "")
        lrc = payload.get("lrc", "")
        if title and lrc:
            path = get_custom_lrc_path(title, artist)
            with open(path, "w", encoding="utf-8") as f:
                f.write(lrc)
            APP_STATE["tap_sync_mode"] = False
            return web.json_response({"ok": True}, headers={"Access-Control-Allow-Origin": "*"})
    except Exception:
        pass
    return web.json_response({"ok": False}, headers={"Access-Control-Allow-Origin": "*"})


async def handle_now_playing(request):
    paused = APP_STATE["manual_pause"] or APP_STATE["smart_paused"]
    reset_offset = APP_STATE["reset_offset_flag"]
    if reset_offset:
        APP_STATE["reset_offset_flag"] = False

    burst = APP_STATE["click_burst"]
    if burst is not None:
        APP_STATE["click_burst"] = None

    pomo_str = ""
    if APP_STATE["pomodoro_active"]:
        rem = APP_STATE["pomodoro_end"] - time.time()
        if rem <= 0:
            if APP_STATE["pomodoro_mode"] == "work":
                APP_STATE["pomodoro_mode"] = "break"
                APP_STATE["pomodoro_end"] = time.time() + 5 * 60
                rem = 5 * 60
            else:
                APP_STATE["pomodoro_mode"] = "work"
                APP_STATE["pomodoro_end"] = time.time() + 25 * 60
                rem = 25 * 60
        mins = int(rem // 60)
        secs = int(rem % 60)
        label = "ФОКУС" if APP_STATE["pomodoro_mode"] == "work" else "ПЕРЕРВА"
        pomo_str = f"{label} {mins:02d}:{secs:02d}"

    hour = datetime.datetime.now().hour
    minute = datetime.datetime.now().minute
    is_night = APP_STATE["auto_night"] and (hour >= 23 or (hour == 22 and minute >= 30) or hour < 7)

    base_payload = {
        "paused": paused,
        "bass": APP_STATE["bass"] if not paused else 0.0,
        "kick": APP_STATE["kick"] if not paused else 0.0,
        "spectrum": APP_STATE["spectrum"] if not paused else [0.0] * 32,
        "cursor": APP_STATE["cursor"],
        "mouse_down": APP_STATE["mouse_down"],
        "click_burst": burst,
        "cpu": APP_STATE["cpu_load"],
        "weather": APP_STATE["weather_text"],
        "pomodoro": pomo_str,
        "night": is_night,
        "snow": APP_STATE["snow_enabled"],
        "frost": APP_STATE["frost_enabled"],
        "particles": APP_STATE["particles_enabled"],
        "ring": APP_STATE["ring_enabled"],
        "tap_sync": APP_STATE["tap_sync_mode"],
        "reset_offset": reset_offset,
    }

    if paused:
        return web.json_response(base_payload, headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})

    try:
        data = await asyncio.wait_for(get_spotify_info(), timeout=1.5)
        data.update(base_payload)
        return web.json_response(data, headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})
    except Exception:
        base_payload.update({"active": False, "playing": False})
        return web.json_response(base_payload, headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})


async def handle_lyrics(request):
    title = request.query.get("title", "")
    artist = request.query.get("artist", "")
    try:
        dur = float(request.query.get("duration", "0"))
    except ValueError:
        dur = 0.0
    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(None, search_lyrics_backend, title, artist, dur)
    return web.json_response(res, headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})


async def handle_index(request):
    index_path = os.path.join(BUNDLE_DIR, "index.html")
    if not os.path.exists(index_path):
        return web.json_response({"error": "index.html not found"}, status=404)
    return web.FileResponse(index_path, headers={"Cache-Control": "no-store"})


def start_server():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/api/now", handle_now_playing)
    app.router.add_get("/api/lyrics", handle_lyrics)
    app.router.add_get("/api/control", handle_control)
    app.router.add_get("/api/accent", handle_accent)
    app.router.add_post("/api/save_lrc", handle_save_lrc)
    runner = web.AppRunner(app)
    loop.run_until_complete(runner.setup())
    site = web.TCPSite(runner, WALLPAPER_HOST, WALLPAPER_PORT, reuse_address=True)
    loop.run_until_complete(site.start())
    loop.run_forever()


def attach_to_desktop(window_title):
    my_hwnd = 0
    for _ in range(50):
        my_hwnd = win32gui.FindWindow(None, window_title)
        if my_hwnd:
            break
        time.sleep(0.1)

    if not my_hwnd:
        return

    APP_STATE["hwnd"] = my_hwnd
    time.sleep(0.5)

    style = win32gui.GetWindowLong(my_hwnd, win32con.GWL_STYLE)
    style &= ~(
        win32con.WS_CAPTION
        | win32con.WS_THICKFRAME
        | win32con.WS_MINIMIZEBOX
        | win32con.WS_MAXIMIZEBOX
        | win32con.WS_SYSMENU
    )
    style |= win32con.WS_POPUP
    win32gui.SetWindowLong(my_hwnd, win32con.GWL_STYLE, style)

    progman = win32gui.FindWindow("Progman", None)
    if progman:
        win32gui.SendMessageTimeout(progman, 0x052C, 0, 0, win32con.SMTO_NORMAL, 1000)

    workerw = 0

    def enum_windows_callback(hwnd, _):
        nonlocal workerw
        shell_view = win32gui.FindWindowEx(hwnd, 0, "SHELLDLL_DefView", None)
        if shell_view != 0:
            workerw = win32gui.FindWindowEx(0, hwnd, "WorkerW", None)

    win32gui.EnumWindows(enum_windows_callback, None)

    if workerw:
        win32gui.SetParent(my_hwnd, workerw)

    apply_window_geometry()
    remove_from_taskbar(my_hwnd)


if __name__ == "__main__":
    threading.Thread(target=start_server, daemon=True).start()
    threading.Thread(target=monitor_fullscreen_apps, daemon=True).start()
    threading.Thread(target=monitor_audio_spectrum, daemon=True).start()
    threading.Thread(target=monitor_system_and_cursor, daemon=True).start()
    threading.Thread(target=monitor_weather, daemon=True).start()
    threading.Thread(target=run_tray, daemon=True).start()

    title = "SpotifyDesktopWallpaper"
    webview.create_window(
        title,
        f"http://{WALLPAPER_HOST}:{WALLPAPER_PORT}/?v={int(time.time())}",
        x=0,
        y=0,
        width=PRIMARY_W,
        height=PRIMARY_H,
        resizable=False,
        frameless=True,
        easy_drag=False,
    )
    threading.Thread(target=attach_to_desktop, args=(title,), daemon=True).start()
    webview.start()