"""Linux: MPRIS через D-Bus, вікно типу «desktop» через X11 / XWayland."""
import os
import re
from pathlib import Path

from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus

from ..state import log
from . import launch_command

NATIVE_CLICKS = False  # кліки ловить сама сторінка
CAN_LIKE = False
CAN_ACCENT = False

PLAYER = "org.mpris.MediaPlayer2.Player"
PATH = "/org/mpris/MediaPlayer2"


class Media:
    def __init__(self):
        self.bus = None

    async def _call(self, dest, path, iface, member, signature="", body=()):
        if self.bus is None or not self.bus.connected:
            self.bus = await MessageBus(bus_type=BusType.SESSION).connect()
        reply = await self.bus.call(Message(destination=dest, path=path, interface=iface, member=member,
                                            signature=signature, body=list(body)))
        if reply.message_type == MessageType.ERROR:
            raise RuntimeError(f"{reply.error_name}: {reply.body[0] if reply.body else ''}")
        return reply.body

    async def _find(self):
        names = (await self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames"))[0]
        return next((n for n in sorted(names) if n.startswith("org.mpris.MediaPlayer2.") and "spotify" in n.lower()), None)

    async def _props(self, name):
        body = await self._call(name, PATH, "org.freedesktop.DBus.Properties", "GetAll", "s", [PLAYER])
        return {k: v.value for k, v in body[0].items()}

    async def get_info(self):
        name = await self._find()
        if not name:
            return None
        props = await self._props(name)
        meta = {k: v.value if isinstance(v, Variant) else v for k, v in props.get("Metadata", {}).items()}
        duration = meta.get("mpris:length", 0) / 1e6
        position = max(0.0, props.get("Position", 0) / 1e6)
        return {
            "playing": props.get("PlaybackStatus") == "Playing",
            "title": meta.get("xesam:title", ""),
            "artist": ", ".join(meta.get("xesam:artist") or []),
            "position": round(min(position, duration) if duration else position, 3),
            "duration": round(duration, 3),
            "art": meta.get("mpris:artUrl"),
        }

    async def control(self, action, pos):
        name = await self._find()
        if not name:
            return
        method = {"toggle": "PlayPause", "next": "Next", "prev": "Previous"}.get(action)
        if method:
            await self._call(name, PATH, PLAYER, method)
        elif action == "seek":
            props = await self._props(name)
            track = props["Metadata"]["mpris:trackid"].value
            await self._call(name, PATH, PLAYER, "SetPosition", "ox", [track, int(pos * 1e6)])


def prepare():
    # Wayland не дозволяє програмі стати шпалерами, а XWayland — дозволяє
    if os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    # Ubuntu 24.04+ забороняє user namespaces, без яких пісочниця Chromium не стартує.
    # Сторінка лише локальна, тому в цьому випадку вимикаємо пісочницю.
    try:
        restricted = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns").read_text().strip() == "1"
    except OSError:
        restricted = False
    if restricted or os.geteuid() == 0:
        os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")


def set_window_flags(window):
    from PySide6.QtCore import Qt
    window.setAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeDesktop)


def attach(window, rect):
    window.setGeometry(rect)
    window.lower()


def mouse_pressed():
    return None


def desktop_focused(window):
    return False


_display = None


def _with_display(fn):
    """Нативні Wayland-вікна X-сервер не показує, тож їх ці перевірки не бачать."""
    global _display
    if not os.environ.get("DISPLAY"):
        return False
    from Xlib import display, error
    try:
        _display = _display or display.Display()
        return fn(_display)
    except (error.XError, error.DisplayError, error.ConnectionClosedError, OSError) as e:
        log.debug("X11: %s", e)
        _display = None
        return False


def _prop(d, window, name):
    value = window.get_full_property(d.intern_atom(name), 0)
    return list(value.value) if value else []


def fullscreen_active():
    def check(d):
        active = _prop(d, d.screen().root, "_NET_ACTIVE_WINDOW")
        if not active or not active[0]:
            return False
        states = _prop(d, d.create_resource_object("window", active[0]), "_NET_WM_STATE")
        return d.intern_atom("_NET_WM_STATE_FULLSCREEN") in states

    return _with_display(check)


def is_covered(window):
    """Чи закритий кожен екран зі шпалерами розгорнутим або повноекранним вікном."""
    from PySide6.QtWidgets import QApplication

    screens = QApplication.screens() if window.multi_monitor else [QApplication.primaryScreen()]
    needed = []
    for screen in screens:
        g, k = screen.geometry(), screen.devicePixelRatio()
        needed.append((g.x(), g.y(), g.width() * k, g.height() * k))

    def check(d):
        from Xlib import error
        root = d.screen().root
        atom = d.intern_atom
        desktop = _prop(d, root, "_NET_CURRENT_DESKTOP")
        centers = []
        for wid in _prop(d, root, "_NET_CLIENT_LIST_STACKING"):
            w = d.create_resource_object("window", wid)
            try:
                states = _prop(d, w, "_NET_WM_STATE")
                on = _prop(d, w, "_NET_WM_DESKTOP")
                if atom("_NET_WM_STATE_HIDDEN") in states or on and on[0] not in (0xFFFFFFFF, *desktop):
                    continue
                maximized = {atom("_NET_WM_STATE_MAXIMIZED_VERT"), atom("_NET_WM_STATE_MAXIMIZED_HORZ")} <= set(states)
                if not maximized and atom("_NET_WM_STATE_FULLSCREEN") not in states:
                    continue
                g, pos = w.get_geometry(), root.translate_coords(w, 0, 0)
                centers.append((pos.x + g.width / 2, pos.y + g.height / 2))
            except error.XError:
                continue  # вікно встигли закрити
        return all(any(x <= cx < x + w and y <= cy < y + h for cx, cy in centers) for x, y, w, h in needed)

    return _with_display(check)


def _autostart_file():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "spotify-wallpaper.desktop"


def _quote(arg):
    """Лапки за специфікацією Desktop Entry: лише подвійні, % подвоюється."""
    return '"' + re.sub(r'(["`$\\])', r"\\\\\1", arg).replace("%", "%%") + '"'


def is_autostart():
    return _autostart_file().exists()


def set_autostart(enabled):
    path = _autostart_file()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[Desktop Entry]\nType=Application\nName=Spotify Wallpaper\n"
                    f"Exec={' '.join(map(_quote, launch_command()))}\nX-GNOME-Autostart-Delay=5\n", encoding="utf-8")
