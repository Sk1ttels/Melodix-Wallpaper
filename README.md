# Spotify Live Wallpaper

Живі шпалери для Windows, macOS і Linux: караоке-текст пісні, що грає у Spotify, обкладинка, візуалізатор звуку, сніг та іній, годинник, погода, список справ і Pomodoro.

## Завантажити

Файли лежать на сторінці [Releases](https://github.com/Sk1ttels/SpotifyWallpaper/releases/latest). Python встановлювати не треба, потрібна лише програма Spotify для комп'ютера.

| ОС | Файл | Як запустити |
|---|---|---|
| Windows 10 / 11 (x64) | `SpotifyWallpaper-Windows-Setup.exe` | Встановити. Або розпакувати `Windows-Portable.zip` і запустити `SpotifyWallpaper.exe` |
| macOS 14+ (M1 і новіші) | `SpotifyWallpaper-macOS-AppleSilicon.dmg` | Перетягнути в Applications |
| macOS 14+ (Intel) | `SpotifyWallpaper-macOS-Intel.dmg` | Перетягнути в Applications |
| Linux x86_64 (glibc 2.35+: Ubuntu 22.04, Debian 12, Fedora 36 і новіші) | `SpotifyWallpaper-Linux-x86_64.AppImage` | `chmod +x`, потім запустити |

Програма не має платного цифрового підпису, тому перший запуск треба підтвердити:

- **Windows:** «Докладніше» → «Усе одно запустити».
- **macOS:** Системні параметри → Приватність і безпека → «Все одно відкрити». Після цього дозволити керування Spotify.

## Керування

Усі налаштування — в меню іконки в треї (на macOS — у рядку меню): пауза, перемикання треків, сніг, іній, Pomodoro, місто для погоди, автозапуск, вихід.

Якщо шпалери не стають на робочий стіл або потрібні кнопки на самій сторінці, увімкніть «Звичайне вікно замість шпалер» чи запустіть програму з `--window`. Закрити її з терміналу можна через `--quit`.

## Що де працює

| | Windows | macOS | Linux |
|---|---|---|---|
| Трек, текст, обкладинка, керування | ✅ | ✅ | ✅ |
| Візуалізатор звуку | ✅ | потрібен [BlackHole](https://github.com/ExistentialAudio/BlackHole) | ✅ PulseAudio / PipeWire |
| Кнопка ♥ | ✅ | — | — |
| Колір панелі під обкладинку | ✅ | — | — |
| Автопауза в повноекранних програмах | ✅ | ✅ | лише для X11 / XWayland-програм |

На Linux шпалери працюють через X11 або XWayland. Тайлові Wayland-композитори (Sway, Hyprland) можуть показати їх звичайним вікном.

## Дані

Налаштування, журнал `app.log` і власні тексти `custom_lyrics/*.lrc` лежать тут:

- Windows: `%APPDATA%\SpotifyWallpaper`
- macOS: `~/Library/Application Support/SpotifyWallpaper`
- Linux: `~/.local/share/SpotifyWallpaper`

Назва треку й виконавець надсилаються до [lrclib.net](https://lrclib.net), щоб знайти текст, а координати обраного міста — до [open-meteo.com](https://open-meteo.com).

## Запуск з коду

```bash
pip install -r requirements-app.txt
python run.py
```

На Ubuntu / Debian для цього потрібні ще `libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xkb1 libxkbcommon-x11-0`.

Збірка: `pip install pyinstaller`, `python packaging/make_icons.py`, `pyinstaller packaging/app.spec`. GitHub Actions збирає всі версії на кожен push, а тег `v*` публікує реліз.

Стара версія лише для Windows (`desktop_wallpaper.py` та інші файли в корені) лишилася без змін.

Шрифт [Oswald](https://github.com/googlefonts/OswaldFont) поширюється за ліцензією SIL OFL.
