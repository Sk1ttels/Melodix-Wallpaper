"""Вікно налаштувань. Усі зміни діють одразу."""
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QPlainTextEdit, QTabWidget, QVBoxLayout, QWidget,
)

from . import lyrics, online
from .i18n import tr
from .state import DATA_DIR, SETTINGS, STATE, log, save_settings


class SettingsWindow(QDialog):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle(tr("Налаштування"))
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        form = self._tab("Вигляд")
        self._combo(form, "Тема", "theme", [(0, "Neon"), (1, "Vinyl"), (2, "Cyber"), (3, "Minimal")])
        self._combo(form, "Шрифт караоке", "font", [(0, "Impact"), (1, "Modern"), (2, "Mono"), (3, "Serif")])
        self._combo(form, "Візуалізатор", "visualizer", [(0, "Хвиля"), (1, "Смужки"), (2, "Імпульс")])
        self._combo(form, "Мова", "language", [("auto", "Як у системі"), ("uk", "Українська"), ("en", "English")],
                    app.change_language)
        self._check(form, "Автоматичний нічний режим (22:30–07:00)", "auto_night")

        form = self._tab("Ефекти")
        self._combo(form, "Пора року", "season", [
            ("auto", "За календарем"), ("winter", "Зима: сніг та іній"), ("spring", "Весна: пелюстки"),
            ("summer", "Літо: дощ"), ("autumn", "Осінь: листя")])
        self._check(form, "Сніг, пелюстки, дощ або листя", "snow_enabled")
        self._check(form, "Замерзле скло по краях (лише взимку)", "frost_enabled")
        self._check(form, "Аудіо-частинки на фоні", "particles_enabled")
        self._check(form, "Бас-кільце навколо тексту", "ring_enabled")

        form = self._tab("Швидкодія")
        self._combo(form, "Кадрів на секунду", "fps",
                    [(30, "30 — економно"), (60, "60 — плавно"), (0, "Без обмежень")])
        self._check(form, "Не малювати, коли шпалери закриті вікнами", "pause_when_covered")
        self._check(form, "Автопауза в повноекранних програмах та іграх", "smart_pause_enabled")

        form = self._tab("Екран")
        self._check(form, "Розтягнути на всі монітори", "multi_monitor", app.open_view)
        self._check(form, "Звичайне вікно замість шпалер", "windowed", app.open_view)

        form = self._tab("Система")
        self._city_row(form)
        autostart = QCheckBox(tr("Запускати разом із системою"))
        autostart.setChecked(app.platform.is_autostart())
        autostart.toggled.connect(self._set_autostart)
        form.addRow(autostart)
        self._check(form, "Шукати тексти в додаткових джерелах", "extra_sources")
        self._check(form, "Повідомляти про нові версії", "check_updates")
        if app.platform.CAN_ACCENT:
            self._check(form, "Колір панелі Windows під обкладинку", "accent_sync")
        folder = QPushButton(tr("Відкрити папку з даними"))
        folder.setAutoDefault(False)
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR))))
        form.addRow(folder)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Закрити"))
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

    def _tab(self, title):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(16, 16, 16, 16)
        form.setVerticalSpacing(12)
        self.tabs.addTab(page, tr(title))
        return form

    def _store(self, key, value, after):
        SETTINGS[key] = value
        save_settings()
        if after:
            after()

    def _check(self, form, text, key, after=None):
        box = QCheckBox(tr(text))
        box.setChecked(SETTINGS[key])
        box.toggled.connect(lambda on: self._store(key, on, after))
        form.addRow(box)

    def _combo(self, form, text, key, options, after=None):
        combo = QComboBox()
        for value, label in options:
            combo.addItem(tr(label), value)
        combo.setCurrentIndex(max(0, combo.findData(SETTINGS[key])))
        combo.activated.connect(lambda _: self._store(key, combo.currentData(), after))
        form.addRow(tr(text), combo)

    def _city_row(self, form):
        self.city = QLineEdit(tr(SETTINGS["city"]))
        find = QPushButton(tr("Знайти"))
        find.setAutoDefault(False)
        find.clicked.connect(self._find_city)
        self.city.returnPressed.connect(self._find_city)
        row = QHBoxLayout()
        row.addWidget(self.city)
        row.addWidget(find)
        form.addRow(tr("Місто для погоди"), row)
        self.note = QLabel()
        self.note.setWordWrap(True)
        form.addRow(self.note)

    def _find_city(self):
        name = self.city.text().strip()
        if not name:
            return
        server = self.app.server
        try:
            place = server.call(online.geocode(server.http, name)).result(10)
        except Exception as e:
            log.info("Пошук міста: %s", e or type(e).__name__)
            self.note.setText(tr("Не вдалося знайти місто: {}").format(e or type(e).__name__))
            return
        if not place:
            self.note.setText(tr("Місто «{}» не знайдено.").format(name))
            return
        SETTINGS.update(city=place["name"], latitude=float(place["latitude"]), longitude=float(place["longitude"]))
        save_settings()
        self.city.setText(place["name"])
        self.note.setText("✓ " + ", ".join(filter(None, (place["name"], place.get("admin1"), place.get("country")))))
        STATE["weather"] = ""
        server.refresh_weather()

    def _set_autostart(self, enabled):
        try:
            self.app.platform.set_autostart(enabled)
        except OSError as e:
            self.note.setText(tr("Не вдалося змінити автозапуск: {}").format(e))


class LyricsWindow(QDialog):
    """Свій текст для поточної пісні: звичайний або LRC з таймінгом."""

    def __init__(self, server):
        super().__init__()
        title, artist, _ = server.track
        self.track = (title, artist)
        self.setWindowTitle(f"{artist} — {title}")
        self.resize(560, 560)
        layout = QVBoxLayout(self)
        hint = QLabel(tr("Вставте текст пісні. Рядки з часом [01:23.45] підсвічуватимуться точно, звичайний текст "
                         "програма розподілить за тривалістю. Порожнє поле повертає автоматичний пошук."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.text = QPlainTextEdit(lyrics.read_custom(title, artist))
        layout.addWidget(self.text)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox()
        save = buttons.addButton(tr("Зберегти"), QDialogButtonBox.ButtonRole.AcceptRole)
        save.setDefault(True)
        buttons.addButton(tr("Закрити"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

    def _save(self):
        try:
            lyrics.save_custom(*self.track, self.text.toPlainText())
        except OSError as e:
            self.note.setText(tr("Не вдалося зберегти: {}").format(e))
            return
        STATE["lyrics_rev"] += 1
        self.close()


class TimingWindow(QDialog):
    """Розмітка часу: пробіл на початку кожного рядка, поки грає пісня."""

    def __init__(self, server):
        super().__init__()
        self.server = server
        self.track = server.track
        title, artist, duration = self.track
        self.lines, self.times = [], []
        self.setWindowTitle(f"{tr('Таймінг тексту')}: {artist} — {title}")
        self.resize(620, 340)
        layout = QVBoxLayout(self)
        hint = QLabel(tr("Почніть пісню спочатку й натискайте ПРОБІЛ у мить, коли починається виділений рядок. "
                         "Backspace повертає на рядок назад."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.view = QLabel(tr("Шукаю текст…"))
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setTextFormat(Qt.TextFormat.PlainText)
        self.view.setWordWrap(True)
        font = self.view.font()
        font.setPointSizeF(font.pointSizeF() * 1.35)
        self.view.setFont(font)
        layout.addWidget(self.view, 1)
        self.status = QLabel()
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.save_button = None
        for text, handler in (("Пісню спочатку", self._restart), ("Зберегти", self._save), ("Закрити", self.close)):
            button = QPushButton(tr(text))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # пробіл має діставатися вікну
            button.setAutoDefault(False)
            button.clicked.connect(handler)
            row.addWidget(button)
            if text == "Зберегти":
                self.save_button = button
        layout.addLayout(row)
        self.save_button.setEnabled(False)
        self.search = server.call(lyrics.find(server.http, title, artist, duration))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(150)

    def _tick(self):
        if self.search and self.search.done():
            search, self.search = self.search, None
            try:
                found = search.result()
                text = found["plain"] or lyrics.strip_times(found["synced"])
            except Exception as e:
                log.warning("Таймінг: %s", e)
                text = ""
            self.lines = [line.strip() for line in text.splitlines() if line.strip()]
            if self.lines:
                self._show_lines()
            else:
                self.view.setText(tr("Тексту немає. Спершу додайте його через «Свій текст пісні…»."))
        if self.server.track and self.server.track[:2] != self.track[:2]:
            self.timer.stop()
            self.lines = []
            self.view.setText(tr("Заграла інша пісня, тому розмітку зупинено."))
            return
        position = max(0, int(self.server.position()))
        self.status.setText(f"{position // 60:02d}:{position % 60:02d}   •   {len(self.times)} / {len(self.lines)}")

    def _show_lines(self):
        i = len(self.times)
        if i == len(self.lines):
            self.view.setText(tr("Готово! Натисніть «Зберегти»."))
        else:
            before = self.lines[i - 1] if i else ""
            self.view.setText("\n\n".join([before, f"▶  {self.lines[i]}  ◀", *self.lines[i + 1:i + 2]]))
        self.save_button.setEnabled(i == len(self.lines))  # інакше решта рядків зникла б

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and self.lines and not event.isAutoRepeat():
            if len(self.times) < len(self.lines):
                self.times.append(self.server.position())
                self._show_lines()
        elif event.key() == Qt.Key.Key_Backspace and self.times:
            self.times.pop()
            self._show_lines()
        else:
            super().keyPressEvent(event)

    def _restart(self):
        self.times = []
        if self.lines:
            self._show_lines()
        self.server.call(self.server.control("seek", 0.0))

    def _save(self):
        rows = []
        for at, line in zip(self.times, self.lines):
            cs = round(at * 100)
            rows.append(f"[{cs // 6000:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}] {line}")
        try:
            lyrics.save_custom(*self.track[:2], "\n".join(rows))
        except OSError as e:
            self.status.setText(tr("Не вдалося зберегти: {}").format(e))
            return
        STATE["lyrics_rev"] += 1
        self.close()
