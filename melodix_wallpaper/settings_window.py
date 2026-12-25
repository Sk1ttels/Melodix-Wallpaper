"""Вікно налаштувань. Усі зміни діють одразу."""
from PySide6.QtCore import QUrl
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
        self.setWindowTitle(f"Melodix Wallpaper — {tr('Налаштування')}")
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

    def __init__(self, title, artist):
        super().__init__()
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
