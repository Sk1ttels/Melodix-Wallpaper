"""Спільний стан програми, шляхи та збереження налаштувань."""
import datetime
import json
import logging
import os
import ssl
import sys
from pathlib import Path

import certifi

log = logging.getLogger("melodix_wallpaper")

APP_NAME = "MelodixWallpaper"
WEB_DIR = Path(__file__).resolve().parent / "web"
NUM_BARS = 32

# Зібрана програма не може покладатися на сертифікати конкретної ОС
SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def _data_dir():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home())
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME


DATA_DIR = _data_dir()
LYRICS_CACHE_DIR = DATA_DIR / "lyrics_cache"
LYRICS_DIR = DATA_DIR / "custom_lyrics"
SETTINGS_FILE = DATA_DIR / "settings.json"

# Те, що зберігається між запусками
SETTINGS = {
    "windowed": False,
    "multi_monitor": False,
    "smart_pause_enabled": False,
    "snow_enabled": True,
    "frost_enabled": True,
    "particles_enabled": True,
    "ring_enabled": True,
    "auto_night": True,
    "accent_sync": False,
    "pause_when_covered": True,
    "fps": 60,  # 0 — без обмежень
    "season": "auto",
    "theme": 0,
    "font": 0,
    "visualizer": 0,
    "language": "auto",
    "check_updates": True,
    "extra_sources": True,
    "city": "Київ",
    "latitude": 50.4501,
    "longitude": 30.5234,
}

# Те, що живе лише під час роботи
STATE = {
    "running": True,
    "manual_pause": False,
    "smart_paused": False,
    "covered": False,  # шпалер не видно: не малюємо, але статистику ведемо
    "pomodoro_active": False,
    "pomodoro_end": 0.0,
    "pomodoro_mode": "work",
    "lyrics_rev": 0,  # зростає, коли сторінці треба перечитати текст
    "reset_offset_flag": False,
    "new_tasks": [],  # завдання з трея, які ще не забрала сторінка
    "insets": [0, 0, 0, 0],  # панелі ОС: ліворуч, згори, праворуч, знизу
    "weather": "",
    "bass": 0.0,
    "kick": 0.0,
    "spectrum": [0.0] * NUM_BARS,
    "cursor": [0.5, 0.5],
    "mouse_down": False,
    "click_burst": None,
    "cpu_load": 0,
    "refresh_rate": 60.0,
}


def is_paused():
    return STATE["manual_pause"] or STATE["smart_paused"]


def current_season(now=None):
    if SETTINGS["season"] != "auto":
        return SETTINGS["season"]
    month = (now or datetime.datetime.now()).month
    if SETTINGS["latitude"] < 0:
        month = (month + 5) % 12 + 1
    return ("winter", "spring", "summer", "autumn")[month % 12 // 3]


def load_settings():
    LYRICS_DIR.mkdir(parents=True, exist_ok=True)
    LYRICS_CACHE_DIR.mkdir(exist_ok=True)
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        for key, value in saved.items():
            default = SETTINGS.get(key)
            # Зіпсоване вручну значення не повинно ламати запуск
            if type(value) is type(default) or isinstance(default, float) and type(value) is int:
                SETTINGS[key] = value
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError) as e:
        log.warning("Не вдалося прочитати налаштування: %s", e)


def save_settings():
    try:
        SETTINGS_FILE.write_text(json.dumps(SETTINGS, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        log.warning("Не вдалося зберегти налаштування: %s", e)
