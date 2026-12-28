"""Точка входу: вікно шпалер, трей та фонові монітори."""
import argparse
import hashlib
import json
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from urllib.parse import quote

import psutil
from PySide6.QtCore import QCoreApplication, QLockFile, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QCursor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QSystemTrayIcon

from . import __version__, online, platforms
from .audio import monitor_audio
from .i18n import language, tr
from .server import Server
from .settings_window import LyricsWindow, SettingsWindow, TimingWindow
from .state import APP_NAME, DATA_DIR, SETTINGS, STATE, load_settings, log

TITLE = "Melodix Wallpaper"
QUIZ_URL = "https://sk1ttels.github.io/Melodix/#artist="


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
        self.page().renderProcessTerminated.connect(self._page_crashed)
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

    def _page_crashed(self, status, code):
        if status != QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            log.warning("Сторінка аварійно завершилася (%s), перезавантажую", code)
            QTimer.singleShot(1000, self.reload)

    def contextMenuEvent(self, event):
        self.menu.popup(event.globalPos())

    def area(self):
        screen = QApplication.primaryScreen()
        return QRect(screen.virtualGeometry() if self.multi_monitor else screen.geometry())

    def insets(self):
        """Скільки пікселів по краях займають панелі та док."""
        area, result = self.area(), [0, 0, 0, 0]
        if self.windowed:
            return result
        for screen in QApplication.screens():
            full, free = screen.geometry(), screen.availableGeometry()
            if not area.contains(full.center()):
                continue
            gaps = (free.left() - full.left(), free.top() - full.top(),
                    full.right() - free.right(), full.bottom() - free.bottom())
            touches = (full.left() <= area.left(), full.top() <= area.top(),
                       full.right() >= area.right(), full.bottom() >= area.bottom())
            result = [max(r, g) if t else r for r, g, t in zip(result, gaps, touches)]
        return result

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

        self.profile = QWebEngineProfile(APP_NAME, qt)
        self.profile.setPersistentStoragePath(str(DATA_DIR / "web"))
        self.profile.setCachePath(str(DATA_DIR / "cache"))

        self.settings_window = None
        self.editor = None
        self.update_url = ""
        self.update_version = ""
        self.update_future = None
        self.menu = self._build_menu()
        self.tray = QSystemTrayIcon(qt.windowIcon(), qt)
        self.tray.setToolTip(TITLE)
        self.tray.setContextMenu(self.menu)
        self.tray.messageClicked.connect(self._open_update)
        self.tray.show()

        self.open_view()
        for signal_ in (qt.screenAdded, qt.screenRemoved, qt.primaryScreenChanged):
            signal_.connect(lambda *_: QTimer.singleShot(1000, self.view_place))
        qt.primaryScreen().geometryChanged.connect(lambda *_: QTimer.singleShot(1000, self.view_place))

        QLocalServer.removeServer(socket_name())  # міг лишитися після збою
        self.instance_server = QLocalServer(qt)
        self.instance_server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.instance_server.newConnection.connect(self._second_launch)
        self.instance_server.listen(socket_name())

        self.timers = []
        self._every(33, self._poll_cursor)
        self._every(1000, self._poll_system)
        self._every(24 * 3600 * 1000, self._check_update)
        QTimer.singleShot(15000, self._check_update)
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
        self.view.load(QUrl(f"{self.server.origin}/?lang={language()}"))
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

        def toggle(text, key, after=None):
            item = QAction(text, menu, checkable=True)
            item.setChecked(STATE[key])

            def changed(checked):
                STATE[key] = checked
                if after:
                    after()

            item.triggered.connect(changed)
            menu.aboutToShow.connect(lambda: item.setChecked(STATE[key]))
            menu.addAction(item)

        def control(name):
            return lambda: self.server.call(self.server.control(name))

        if self.update_version:
            action(tr("Доступна версія {}").format(self.update_version), self._open_update)
            menu.addSeparator()
        action(tr("⏯ Пауза / Відтворити"), control("toggle"))
        action(tr("⏭ Наступний трек"), control("next"))
        action(tr("⏮ Попередній трек"), control("prev"))
        action(tr("🎵 Вгадай пісні цього виконавця"), self.play_quiz)
        menu.addSeparator()
        toggle(tr("Пауза анімації"), "manual_pause")
        toggle(tr("Pomodoro таймер (25 / 5 хв)"), "pomodoro_active", self._start_pomodoro)
        action(tr("Додати завдання…"), self.add_task)
        menu.addSeparator()
        action(tr("Свій текст пісні…"), lambda: self.open_editor(LyricsWindow))
        action(tr("Таймінг тексту…"), lambda: self.open_editor(TimingWindow))
        action(tr("Скинути зсув тексту (0.00с)"), lambda: STATE.update(reset_offset_flag=True))
        menu.addSeparator()
        action(tr("Налаштування…"), self.open_settings)
        action(tr("Вихід"), self.qt.quit)
        return menu

    def _rebuild_menu(self):
        old, self.menu = self.menu, self._build_menu()
        self.tray.setContextMenu(self.menu)
        self.view.menu = self.menu
        old.deleteLater()

    def open_settings(self, tab=0):
        if self.settings_window:
            self.settings_window.close()
            self.settings_window.deleteLater()
        self.settings_window = SettingsWindow(self)
        self.settings_window.tabs.setCurrentIndex(tab)
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def _second_launch(self):
        self.instance_server.nextPendingConnection().deleteLater()
        self.open_settings()

    def open_editor(self, window_class):
        if not self.server.track:
            self.tray.showMessage(TITLE, tr("Спершу увімкніть пісню у Spotify."))
            return
        if self.editor:
            self.editor.close()
            self.editor.deleteLater()
        self.editor = window_class(self.server)
        self.editor.show()
        self.editor.raise_()
        self.editor.activateWindow()

    def play_quiz(self):
        """Відкриває Melodix із піснями виконавця, який зараз грає. Ім'я лежить після #, тому на сервер сайту не йде."""
        if not self.server.track or not self.server.track[1]:
            self.tray.showMessage(TITLE, tr("Спершу увімкніть пісню у Spotify."))
            return
        QDesktopServices.openUrl(QUrl.fromEncoded((QUIZ_URL + quote(self.server.track[1], safe="")).encode()))

    def add_task(self):
        text, ok = QInputDialog.getText(None, TITLE, tr("Нове завдання:"))
        if ok and text.strip():
            STATE["new_tasks"].append(text.strip())

    def change_language(self):
        self._rebuild_menu()
        self.open_view()
        self.server.refresh_weather()
        QTimer.singleShot(0, self.open_settings)  # не знищувати вікно з його ж обробника

    def _start_pomodoro(self):
        STATE.update(pomodoro_mode="work", pomodoro_end=time.time() + 25 * 60)

    # --- оновлення ---
    def _check_update(self):
        if SETTINGS["check_updates"]:
            self.update_future = self.server.call(online.latest_release(self.server.http))

    def _finish_update_check(self):
        future, self.update_future = self.update_future, None
        try:
            found = future.result()
        except Exception as e:
            log.info("Перевірка оновлень: %s", e or type(e).__name__)
            return
        if found and found[0] != self.update_version:
            self.update_version, self.update_url = found
            self._rebuild_menu()
            self.tray.showMessage(tr("Доступна версія {}").format(self.update_version),
                                  tr("Натисніть, щоб відкрити сторінку завантаження."))

    def _open_update(self):
        if self.update_url:
            QDesktopServices.openUrl(QUrl(self.update_url))

    # --- монітори (головний потік) ---
    def _poll_cursor(self):
        if STATE["covered"] or STATE["manual_pause"] or STATE["smart_paused"]:
            return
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
            if down and not self.prev_down and not self.view.windowed and self.platform.desktop_focused(self.view):
                STATE["click_burst"] = [round(x, 3), round(y, 3), round(time.time(), 3)]
            self.prev_down = down
        except Exception as e:
            log.debug("Курсор: %s", e)

    def _poll_system(self):
        STATE["insets"] = self.view.insets()
        STATE["refresh_rate"] = self.view.screen().refreshRate()
        STATE["cpu_load"] = round(psutil.cpu_percent())
        try:
            STATE["smart_paused"] = SETTINGS["smart_pause_enabled"] and self.platform.fullscreen_active()
        except Exception as e:
            log.debug("Повноекранний режим: %s", e)
            STATE["smart_paused"] = False
        try:
            STATE["covered"] = bool(SETTINGS["pause_when_covered"] and not self.view.windowed
                                    and self.platform.is_covered(self.view))
        except Exception as e:
            log.debug("Перекриття вікнами: %s", e)
            STATE["covered"] = False
        if self.update_future and self.update_future.done():
            self._finish_update_check()


def socket_name():
    return f"{APP_NAME}-{hashlib.sha1(str(DATA_DIR).encode()).hexdigest()[:12]}"


def setup_logging():
    handlers = [logging.handlers.RotatingFileHandler(DATA_DIR / "app.log", maxBytes=512_000, backupCount=1, encoding="utf-8")]
    if sys.stderr:  # у віконній збірці Windows консолі немає
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)


def smoke_test(app, report):
    """Для CI: чи завантажилась сторінка, чи працює сервер і чи відповідає медіа-API ОС."""
    SETTINGS["pause_when_covered"] = False  # інакше перевірка малювання залежить від чужих вікон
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

        # Сторінка може працювати, а відеодрайвер — показувати чорний екран
        image = app.view.grab().toImage()
        colors = {image.pixel(image.width() * x // 40, image.height() * y // 40) for x in range(40) for y in range(40)}
        result["drawn_colors"] = len(colors)

        # Виклики ОС, помилки яких у звичайній роботі лише пишуться в журнал
        native = {}
        for name, check in (
            ("covered", lambda: app.platform.is_covered(app.view)),
            ("fullscreen", app.platform.fullscreen_active),
            ("desktop_focused", lambda: app.platform.desktop_focused(app.view)),
            ("autostart", app.platform.is_autostart),
            ("settings", lambda: app.open_settings() is None),
        ):
            try:
                native[name] = bool(check())
            except Exception as e:
                native[name] = f"{type(e).__name__}: {e}"
        result["native"] = native
        native_ok = all(isinstance(v, bool) for v in native.values())

        def done(value):
            result["page"] = value
            with open(report, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            app.qt.exit(0 if value is True and result["media_ok"] and native_ok and len(colors) > 20 else 1)

        app.view.page().runJavaScript("Boolean(window.wallpaperReady)", done)

    QTimer.singleShot(6000, finish)
    QTimer.singleShot(40000, lambda: app.qt.exit(2))


def main():
    parser = argparse.ArgumentParser(prog="melodix-wallpaper", description=TITLE)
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
        QCoreApplication(sys.argv[:1])
        socket = QLocalSocket()
        socket.connectToServer(socket_name())  # запущена копія відкриє налаштування
        socket.waitForConnected(1000)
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
    qt.setDesktopFileName("melodix-wallpaper")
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
