"""Точка входу: вікно шпалер, трей та фонові монітори."""
import argparse
import json
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time

import psutil
from PySide6.QtCore import QLockFile, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QCursor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QSystemTrayIcon

from . import __version__, online, platforms
from .audio import monitor_audio
from .server import Server
from .state import APP_NAME, DATA_DIR, SETTINGS, STATE, load_settings, log, save_settings

TITLE = "Spotify Live Wallpaper"


def make_icon(size=256):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(29, 185, 84))
    p.drawEllipse(3, 3, 58, 58)
    p.setPen(QPen(QColor(10, 10, 14), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for x, top, bottom in ((18, 27, 37), (27, 18, 46), (37, 23, 41), (46, 28, 36)):
        p.drawLine(x, top, x, bottom)
    p.end()
    return QIcon(pixmap)


class Wallpaper(QWebEngineView):
    """Вікно сторінки: або шпалери на робочому столі, або звичайне вікно."""

    def __init__(self, profile, platform, menu):
        super().__init__()
        self.platform = platform
        self.menu = menu
        self.multi_monitor = SETTINGS["multi_monitor"]
        self.windowed = SETTINGS["windowed"]
        self.setPage(QWebEnginePage(profile, self))
        self.page().setBackgroundColor(QColor(9, 9, 13))
        self.setWindowTitle(TITLE)
        if self.windowed:
            self.resize(1280, 720)
        else:
            flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnBottomHint
            if sys.platform == "darwin":
                flags |= Qt.WindowType.WindowDoesNotAcceptFocus
            self.setWindowFlags(flags)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            platform.set_window_flags(self)

    def contextMenuEvent(self, event):
        self.menu.popup(event.globalPos())

    def area(self):
        screen = QApplication.primaryScreen()
        return QRect(screen.virtualGeometry() if self.multi_monitor else screen.geometry())

    def place(self):
        if self.windowed:
            self.show()
            return
        self.setGeometry(self.area())
        self.show()
        self.platform.attach(self, self.area())

    def closeEvent(self, event):
        super().closeEvent(event)
        if self.windowed and event.spontaneous():
            QApplication.quit()


class App:
    def __init__(self, qt, platform, server):
        self.qt = qt
        self.platform = platform
        self.server = server
        self.prev_down = False
        self.view = None
        self.old_views = []

        self.profile = QWebEngineProfile(APP_NAME, qt)
        self.profile.setPersistentStoragePath(str(DATA_DIR / "web"))
        self.profile.setCachePath(str(DATA_DIR / "cache"))

        self.menu = self._build_menu()
        self.tray = QSystemTrayIcon(qt.windowIcon(), qt)
        self.tray.setToolTip(TITLE)
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.open_view()
        for signal_ in (qt.screenAdded, qt.screenRemoved, qt.primaryScreenChanged):
            signal_.connect(lambda *_: QTimer.singleShot(1000, self.view_place))
        qt.primaryScreen().geometryChanged.connect(lambda *_: QTimer.singleShot(1000, self.view_place))

        self.timers = []
        self._every(50, self._poll_cursor)
        self._every(1000, self._poll_system)
        psutil.cpu_percent()
        threading.Thread(target=monitor_audio, daemon=True, name="audio").start()

    def _every(self, ms, fn):
        timer = QTimer(self.qt)
        timer.timeout.connect(fn)
        timer.start(ms)
        self.timers.append(timer)

    # --- вікно ---
    def open_view(self):
        old, self.view = self.view, Wallpaper(self.profile, self.platform, self.menu)
        self.view.load(QUrl(self.server.origin + "/"))
        self.view.place()
        if old:
            old.close()
            old.deleteLater()

    def view_place(self):
        self.view.place()

    # --- меню ---
    def _build_menu(self):
        menu = QMenu()

        def action(text, fn):
            item = QAction(text, menu)
            item.triggered.connect(lambda *_: fn())
            menu.addAction(item)

        def toggle(text, store, key, after=None):
            item = QAction(text, menu, checkable=True)
            item.setChecked(bool(store[key]))

            def changed(checked):
                store[key] = checked
                if store is SETTINGS:
                    save_settings()
                if after:
                    after()

            item.triggered.connect(changed)
            menu.aboutToShow.connect(lambda: item.setChecked(bool(store[key])))
            menu.addAction(item)

        def control(name):
            return lambda: self.server.call(self.server.control(name))

        action("⏯ Пауза / Відтворити", control("toggle"))
        action("⏭ Наступний трек", control("next"))
        action("⏮ Попередній трек", control("prev"))
        menu.addSeparator()
        toggle("Пауза анімації", STATE, "manual_pause")
        toggle("Автопауза в іграх (Smart Mode)", SETTINGS, "smart_pause_enabled")
        toggle("Розтягнути на всі монітори", SETTINGS, "multi_monitor", self.open_view)
        toggle("Звичайне вікно замість шпалер", SETTINGS, "windowed", self.open_view)
        menu.addSeparator()
        toggle("Зимовий сніг та замети", SETTINGS, "snow_enabled")
        toggle("Замерзле скло по краях (іній)", SETTINGS, "frost_enabled")
        toggle("Аудіо-частинки на фоні", SETTINGS, "particles_enabled")
        toggle("Бас-кільце навколо тексту", SETTINGS, "ring_enabled")
        toggle("Автоматичний нічний режим", SETTINGS, "auto_night")
        if self.platform.CAN_ACCENT:
            toggle("Колір панелі Windows під обкладинку", SETTINGS, "accent_sync")
        menu.addSeparator()
        toggle("Pomodoro таймер (25 / 5 хв)", STATE, "pomodoro_active", self._start_pomodoro)
        toggle("Редактор таймінгу тексту (Пробіл)", STATE, "tap_sync_mode")
        action("Скинути зсув тексту (0.00с)", lambda: STATE.update(reset_offset_flag=True))
        action("Місто для погоди…", self._choose_city)
        autostart = QAction("Запускати разом із системою", menu, checkable=True)
        autostart.setChecked(self.platform.is_autostart())
        autostart.triggered.connect(self._set_autostart)
        menu.addAction(autostart)
        menu.addSeparator()
        action("Вихід", self.qt.quit)
        return menu

    def _start_pomodoro(self):
        STATE.update(pomodoro_mode="work", pomodoro_end=time.time() + 25 * 60)

    def _set_autostart(self, enabled):
        try:
            self.platform.set_autostart(enabled)
        except OSError as e:
            QMessageBox.warning(None, TITLE, f"Не вдалося змінити автозапуск: {e}")

    def _choose_city(self):
        name, ok = QInputDialog.getText(None, TITLE, "Місто для погоди:", text=SETTINGS["city"])
        if not ok or not name.strip():
            return
        try:
            place = self.server.call(online.geocode(self.server.http, name.strip())).result(10)
        except Exception as e:
            QMessageBox.warning(None, TITLE, f"Не вдалося знайти місто: {e or type(e).__name__}")
            return
        if not place:
            QMessageBox.warning(None, TITLE, f"Місто «{name}» не знайдено.")
            return
        SETTINGS.update(city=place["name"], latitude=place["latitude"], longitude=place["longitude"])
        save_settings()
        STATE["weather"] = ""
        self.server.refresh_weather()

    # --- монітори (головний потік) ---
    def _poll_cursor(self):
        area = self.view.geometry() if self.view.windowed else self.view.area()
        pos = QCursor.pos()
        x = min(1.0, max(0.0, (pos.x() - area.x()) / max(1, area.width())))
        y = min(1.0, max(0.0, (pos.y() - area.y()) / max(1, area.height())))
        STATE["cursor"] = [round(x, 3), round(y, 3)]
        try:
            down = self.platform.mouse_pressed()
            if down is None:
                return
            STATE["mouse_down"] = down
            if down and not self.prev_down and self.platform.desktop_focused(self.view):
                STATE["click_burst"] = [round(x, 3), round(y, 3), round(time.time(), 3)]
            self.prev_down = down
        except Exception as e:
            log.debug("Курсор: %s", e)

    def _poll_system(self):
        STATE["cpu_load"] = round(psutil.cpu_percent())
        try:
            STATE["smart_paused"] = SETTINGS["smart_pause_enabled"] and self.platform.fullscreen_active()
        except Exception as e:
            log.debug("Повноекранний режим: %s", e)
            STATE["smart_paused"] = False


def setup_logging():
    handlers = [logging.handlers.RotatingFileHandler(DATA_DIR / "app.log", maxBytes=512_000, backupCount=1, encoding="utf-8")]
    if sys.stderr:  # у віконній збірці Windows консолі немає
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)


def smoke_test(app, report):
    """Для CI: чи завантажилась сторінка, чи працює сервер і чи відповідає медіа-API ОС."""
    result = {"version": __version__, "platform": sys.platform, "page": False, "media": None, "audio_module": False}

    def finish():
        try:
            result["media"] = app.server.call(app.server.media_info()).result(8)
            result["media"].pop("cover", None)
            result["media_ok"] = True
        except Exception as e:
            result.update(media=f"{type(e).__name__}: {e}", media_ok=False)
        try:
            import soundcard  # noqa: F401
            result["audio_module"] = True
        except Exception as e:
            result["audio_module"] = f"{type(e).__name__}: {e}"

        def done(value):
            result["page"] = value
            with open(report, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            app.qt.exit(0 if value is True and result["media_ok"] else 1)

        app.view.page().runJavaScript("Boolean(window.wallpaperReady)", done)

    QTimer.singleShot(6000, finish)
    QTimer.singleShot(40000, lambda: app.qt.exit(2))


def main():
    parser = argparse.ArgumentParser(prog="spotify-wallpaper", description=TITLE)
    parser.add_argument("--window", action="store_true", help="відкрити у звичайному вікні")
    parser.add_argument("--quit", action="store_true", help="закрити запущену копію")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--smoke-test", metavar="FILE", help=argparse.SUPPRESS)
    args = parser.parse_args()

    load_settings()
    setup_logging()
    lock = QLockFile(str(DATA_DIR / "app.lock"))
    lock.setStaleLockTime(0)
    if args.quit:
        if lock.tryLock(0):
            print("Програма не запущена.")
        else:
            os.kill(lock.getLockInfo()[0], signal.SIGTERM)
        return 0
    if not lock.tryLock(500):
        log.warning("Програма вже запущена.")
        return 0
    if args.window:
        SETTINGS["windowed"] = True

    platform = platforms.current()
    platform.prepare()
    signal.signal(signal.SIGTERM, lambda *_: QApplication.quit())
    signal.signal(signal.SIGINT, lambda *_: QApplication.quit())

    qt = QApplication(sys.argv[:1])
    qt.setApplicationName(APP_NAME)
    qt.setApplicationDisplayName(TITLE)
    qt.setDesktopFileName("spotify-wallpaper")
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(make_icon())

    server = Server(platform)
    try:
        server.start()
    except RuntimeError as e:
        log.error("%s", e)
        QMessageBox.critical(None, TITLE, str(e))
        return 1
    app = App(qt, platform, server)
    log.info("Запущено %s на %s", __version__, server.origin)
    if args.smoke_test:
        smoke_test(app, args.smoke_test)
    code = qt.exec()
    STATE["running"] = False
    app.view.close()
    lock.unlock()
    # Потоки звуку й сервера сидять у системних викликах, чекати їх немає сенсу
    logging.shutdown()
    os._exit(code)
