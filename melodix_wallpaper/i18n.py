"""Українська — мова оригіналу, англійська — зі словника."""
from .state import SETTINGS

EN = {
    "Київ": "Kyiv",
    "ФОКУС": "FOCUS",
    "ПЕРЕРВА": "BREAK",
    "⏯ Пауза / Відтворити": "⏯ Play / Pause",
    "⏭ Наступний трек": "⏭ Next track",
    "⏮ Попередній трек": "⏮ Previous track",
    "🎵 Вгадай пісні цього виконавця": "🎵 Guess songs by this artist",
    "Пауза анімації": "Pause animation",
    "Pomodoro таймер (25 / 5 хв)": "Pomodoro timer (25 / 5 min)",
    "Додати завдання…": "Add a task…",
    "Нове завдання:": "New task:",
    "Таймінг тексту…": "Lyrics timing…",
    "Таймінг тексту": "Lyrics timing",
    "Шукаю текст…": "Looking for lyrics…",
    "Пісню спочатку": "Restart song",
    "Почніть пісню спочатку й натискайте ПРОБІЛ у мить, коли починається виділений рядок. "
    "Backspace повертає на рядок назад.":
        "Restart the song and press SPACE the moment the highlighted line starts. Backspace goes one line back.",
    "Тексту немає. Спершу додайте його через «Свій текст пісні…».": "No lyrics. Add them first with “Custom lyrics…”.",
    "Заграла інша пісня, тому розмітку зупинено.": "Another song started, so timing has stopped.",
    "Готово! Натисніть «Зберегти».": "Done! Press “Save”.",
    "Скинути зсув тексту (0.00с)": "Reset lyrics offset (0.00s)",
    "Налаштування…": "Settings…",
    "Налаштування": "Settings",
    "Вихід": "Quit",
    "Закрити": "Close",
    "Зберегти": "Save",
    "Свій текст пісні…": "Custom lyrics…",
    "Спершу увімкніть пісню у Spotify.": "Play a song on Spotify first.",
    "Не вдалося зберегти: {}": "Could not save: {}",
    "Шукати тексти в додаткових джерелах": "Search extra lyrics sources",
    "Вставте текст пісні. Рядки з часом [01:23.45] підсвічуватимуться точно, звичайний текст "
    "програма розподілить за тривалістю. Порожнє поле повертає автоматичний пошук.":
        "Paste the lyrics. Lines with times like [01:23.45] are highlighted exactly; plain text is spread over the "
        "song length. Leave the field empty to go back to automatic search.",
    "Вигляд": "Appearance",
    "Тема": "Theme",
    "Шрифт караоке": "Karaoke font",
    "Візуалізатор": "Visualizer",
    "Хвиля": "Wave",
    "Смужки": "Bars",
    "Імпульс": "Pulse",
    "Мова": "Language",
    "Як у системі": "Same as system",
    "Автоматичний нічний режим (22:30–07:00)": "Automatic night mode (22:30–07:00)",
    "Ефекти": "Effects",
    "Пора року": "Season",
    "За календарем": "By calendar",
    "Зима: сніг та іній": "Winter: snow and frost",
    "Весна: пелюстки": "Spring: petals",
    "Літо: дощ": "Summer: rain",
    "Осінь: листя": "Autumn: leaves",
    "Сніг, пелюстки, дощ або листя": "Snow, petals, rain or leaves",
    "Замерзле скло по краях (лише взимку)": "Frosted glass edges (winter only)",
    "Аудіо-частинки на фоні": "Audio particles in the background",
    "Бас-кільце навколо тексту": "Bass ring around the lyrics",
    "Швидкодія": "Performance",
    "Кадрів на секунду": "Frames per second",
    "30 — економно": "30 — power saving",
    "60 — плавно": "60 — smooth",
    "Без обмежень": "Unlimited",
    "Не малювати, коли шпалери закриті вікнами": "Stop drawing when windows cover the wallpaper",
    "Автопауза в повноекранних програмах та іграх": "Pause in full-screen apps and games",
    "Екран": "Screen",
    "Розтягнути на всі монітори": "Stretch across all monitors",
    "Звичайне вікно замість шпалер": "Regular window instead of wallpaper",
    "Система": "System",
    "Місто для погоди": "Weather city",
    "Знайти": "Find",
    "Запускати разом із системою": "Start with the system",
    "Повідомляти про нові версії": "Notify about new versions",
    "Колір панелі Windows під обкладинку": "Match Windows accent color to the cover",
    "Відкрити папку з даними": "Open data folder",
    "Місто «{}» не знайдено.": "City “{}” was not found.",
    "Не вдалося знайти місто: {}": "Could not look up the city: {}",
    "Не вдалося змінити автозапуск: {}": "Could not change autostart: {}",
    "Доступна версія {}": "Version {} is available",
    "Натисніть, щоб відкрити сторінку завантаження.": "Click to open the download page.",
}


def language():
    if SETTINGS["language"] in ("uk", "en"):
        return SETTINGS["language"]
    from PySide6.QtCore import QLocale
    return "uk" if any(name.startswith("uk") for name in QLocale.system().uiLanguages()[:1]) else "en"


def tr(text):
    return EN.get(text, text) if language() == "en" else text
