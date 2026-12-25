# Melodix Wallpaper

Живі шпалери для Windows, macOS і Linux: караоке-текст пісні, що грає у Spotify, обкладинка, візуалізатор звуку, сніг та іній, годинник, погода, список справ і Pomodoro.

![Шпалери з караоке-текстом](docs/screenshot.jpg)

*The interface is also available in English and follows the system language.*

## Завантажити

Файли лежать на сторінці [Releases](https://github.com/Sk1ttels/Melodix-Wallpaper/releases/latest). Python встановлювати не треба, потрібна лише програма Spotify для комп'ютера.

| ОС | Файл | Як запустити |
|---|---|---|
| Windows 10 / 11 (x64) | `MelodixWallpaper-Windows-Setup.exe` | Встановити. Або розпакувати `Windows-Portable.zip` і запустити `MelodixWallpaper.exe` |
| macOS 14+ (M1 і новіші) | `MelodixWallpaper-macOS-AppleSilicon.dmg` | Перетягнути в Applications |
| macOS 14+ (Intel) | `MelodixWallpaper-macOS-Intel.dmg` | Перетягнути в Applications |
| Linux x86_64 (glibc 2.35+: Ubuntu 22.04, Debian 12, Fedora 36 і новіші) | `MelodixWallpaper-Linux-x86_64.AppImage` | `chmod +x`, потім запустити |

Програма не має платного цифрового підпису, тому перший запуск треба підтвердити:

- **Windows:** «Докладніше» → «Усе одно запустити».
- **macOS:** Системні параметри → Приватність і безпека → «Все одно відкрити». Після цього дозволити керування Spotify.

## Керування

Іконка в треї (на macOS — у рядку меню) дає перемикання треків, паузу, Pomodoro, завдання, свій текст і таймінг пісні та «Налаштування…». Повторний запуск програми теж відкриває налаштування. У налаштуваннях:

- **Вигляд:** тема, шрифт, візуалізатор, мова (українська або англійська), нічний режим.
- **Ефекти:** пора року за календарем або вручну — сніг та іній, пелюстки, дощ чи листя.
- **Швидкодія:** 30 / 60 кадрів або без обмежень. Коли шпалери закриті вікнами, малювання зупиняється.
- **Екран:** усі монітори або звичайне вікно.
- **Система:** місто для погоди, автозапуск, сповіщення про нові версії.

![Пори року](docs/seasons.jpg)

### Тексти пісень

Текст шукається в lrclib.net, а якщо там немає — у NetEase Music і lyrics.ovh (додаткові джерела можна вимкнути на вкладці «Система»). Чужі пісні зі схожою назвою відкидаються. Якщо тексту немає ніде або він неправильний, додайте свій: меню в треї → «Свій текст пісні…». Підходить і звичайний текст, і LRC з таймінгом. Таймінг можна розставити самому: «Таймінг тексту…», далі пробіл на початку кожного рядка.

Якщо шпалери не стають на робочий стіл або потрібні кнопки на самій сторінці, увімкніть «Звичайне вікно замість шпалер» на вкладці «Екран» чи запустіть програму з `--window`. Закрити її з терміналу можна через `--quit`.

## Що де працює

| | Windows | macOS | Linux |
|---|---|---|---|
| Трек, текст, обкладинка, керування | ✅ | ✅ | ✅ |
| Візуалізатор звуку | ✅ | потрібен [BlackHole](https://github.com/ExistentialAudio/BlackHole) | ✅ PulseAudio / PipeWire |
| Кнопка ♥ | ✅ | — | — |
| Колір панелі під обкладинку | ✅ | — | — |
| Зупинка, коли шпалери закриті, та автопауза в повноекранних програмах | ✅ | ✅ | лише для X11 / XWayland-програм |

На Linux шпалери працюють через X11 або XWayland. Тайлові Wayland-композитори (Sway, Hyprland) можуть показати їх звичайним вікном.

## Дані

Налаштування, журнал `app.log` і власні тексти `custom_lyrics/*.lrc` лежать тут:

- Windows: `%APPDATA%\MelodixWallpaper`
- macOS: `~/Library/Application Support/MelodixWallpaper`
- Linux: `~/.local/share/MelodixWallpaper`

Знайдені тексти зберігаються в `lyrics_cache`, тому вдруге з’являються одразу й без інтернету.

Назва треку й виконавець надсилаються до [lrclib.net](https://lrclib.net), щоб знайти текст (якщо не знайдено — ще до music.163.com та lyrics.ovh), а координати обраного міста — до [open-meteo.com](https://open-meteo.com). Раз на день програма питає в GitHub, чи є нова версія; це можна вимкнути.

## Запуск з коду

```bash
pip install -r requirements-app.txt
python run.py
```

На Ubuntu / Debian для цього потрібні ще `libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xkb1 libxkbcommon-x11-0`.

Збірка: `pip install pyinstaller`, `python packaging/make_icons.py`, `pyinstaller packaging/app.spec`. GitHub Actions збирає всі версії на кожен push, а тег `v*` публікує реліз.

Стара версія лише для Windows (`desktop_wallpaper.py`, `index.html`, `.vbs`, `build_exe.bat`) поки лишається в корені.

Шрифт [Oswald](https://github.com/googlefonts/OswaldFont) поширюється за ліцензією SIL OFL.
