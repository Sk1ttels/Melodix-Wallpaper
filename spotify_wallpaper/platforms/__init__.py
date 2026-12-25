"""Вибір реалізації під поточну ОС.

Кожен модуль надає: Media, prepare(), attach(), mouse_pressed(), desktop_focused(),
fullscreen_active(), is_covered(), is_autostart(), set_autostart() та прапорці NATIVE_CLICKS, CAN_*.
"""
import sys


def launch_command():
    """Команда, якою ОС може запустити саме цю копію програми."""
    import os
    from pathlib import Path

    if os.environ.get("APPIMAGE"):
        return [os.environ["APPIMAGE"]]
    if getattr(sys, "frozen", False):
        return [sys.executable]
    exe = sys.executable
    if sys.platform == "win32":
        exe = exe.replace("python.exe", "pythonw.exe")
    return [exe, str(Path(__file__).resolve().parents[2] / "run.py")]


def current():
    if sys.platform == "win32":
        from . import windows as module
    elif sys.platform == "darwin":
        from . import macos as module
    else:
        from . import linux as module
    return module
