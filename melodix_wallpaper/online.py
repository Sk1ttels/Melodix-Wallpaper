"""Тексти пісень (lrclib.net) та погода (open-meteo.com)."""
import asyncio
import hashlib
import json
import re
import time

import aiohttp

from . import __version__
from .i18n import language, tr
from .state import LYRICS_CACHE_DIR, LYRICS_DIR, SETTINGS, SSL_CONTEXT, STATE, log

LRCLIB = "https://lrclib.net/api/"
RELEASES = "https://api.github.com/repos/Sk1ttels/Melodix-Wallpaper/releases/latest"
CACHE_LIMIT = 2000
PLAIN_TTL = 7 * 86400


def new_session():
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=SSL_CONTEXT),
        timeout=aiohttp.ClientTimeout(total=8),
        headers={"User-Agent": f"MelodixWallpaper/{__version__}"},
        trust_env=True,
    )


def custom_lrc_path(title, artist):
    safe = re.sub(r'[\\/*?:"<>|\x00-\x1f]', "", f"{artist} - {title}").strip()
    # Файлові системи обмежують ім'я 255 байтами, кирилиця займає по два
    safe = safe.encode("utf-8")[:240].decode("utf-8", "ignore")
    return LYRICS_DIR / f"{safe}.lrc"


def _cache_path(title, artist, duration):
    key = f"{artist}\n{title}\n{int(duration)}".lower()
    return LYRICS_CACHE_DIR / (hashlib.sha1(key.encode()).hexdigest() + ".json")


def _read_cache(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"synced": data["synced"], "plain": data["plain"]}, time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return None, 0
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.info("Кеш текстів: %s", e)
        return None, 0


def _write_cache(path, lyrics):
    try:
        path.write_text(json.dumps(lyrics, ensure_ascii=False), encoding="utf-8")
        files = sorted(LYRICS_CACHE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for old in files[:-CACHE_LIMIT]:
            old.unlink(missing_ok=True)
    except OSError as e:
        log.info("Кеш текстів: %s", e)


async def find_lyrics(http, title, artist, duration):
    custom = _custom_lyrics(title, artist)
    if custom:
        return custom
    path = _cache_path(title, artist, duration)
    cached, age = _read_cache(path)
    # Текст без таймінгу час від часу перепитуємо: синхронізований міг з'явитися
    if cached and (cached["synced"] or age < PLAIN_TTL):
        return cached
    found = await _search_lyrics(http, title, artist, duration)
    if found["synced"] or found["plain"]:
        _write_cache(path, found)
        return found
    return cached or found


def _custom_lyrics(title, artist):
    path = custom_lrc_path(title, artist)
    try:
        text = path.read_text(encoding="utf-8")
        if text.strip():
            return {"synced": text, "plain": ""}
    except FileNotFoundError:
        pass
    except (OSError, UnicodeDecodeError) as e:
        log.warning("Не вдалося прочитати %s: %s", path, e)
    return None


async def _search_lyrics(http, title, artist, duration):
    clean = re.sub(r"\(.*?\)|\[.*?\]", "", title).strip() or title
    main_artist = artist.split(",")[0].strip()
    queries = [
        ("get", {"track_name": title, "artist_name": artist, "duration": str(int(duration))}),
        ("search", {"track_name": title, "artist_name": artist}),
        ("search", {"track_name": clean, "artist_name": main_artist}),
        ("search", {"q": f"{main_artist} {clean}"}),
    ]
    plain = ""
    for endpoint, params in queries:
        try:
            async with http.get(LRCLIB + endpoint, params=params) as resp:
                if resp.status != 200:
                    continue
                data = await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            log.info("lrclib: %s", e or type(e).__name__)
            continue
        items = [data] if isinstance(data, dict) else data or []
        synced = [x for x in items if len((x.get("syncedLyrics") or "").splitlines()) >= 4]
        if synced:
            if duration > 0:
                synced.sort(key=lambda x: (abs((x.get("duration") or duration) - duration), -len(x["syncedLyrics"])))
            return {"synced": synced[0]["syncedLyrics"], "plain": synced[0].get("plainLyrics") or ""}
        plain = plain or next((x["plainLyrics"] for x in items if x.get("plainLyrics")), "")
        if plain:
            break
    return {"synced": "", "plain": plain}


def _weather_icon(code):
    if code in (1, 2, 3):
        return "⛅"
    if code in (45, 48):
        return "🌫"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "🌧"
    if 71 <= code <= 77 or code in (85, 86):
        return "❄"
    if code >= 95:
        return "⛈"
    return "☀"


async def weather_loop(http, wake):
    """Оновлює погоду кожні 30 хв або одразу після зміни міста."""
    while True:
        delay = 60
        city = SETTINGS["city"]
        try:
            params = {
                "latitude": str(SETTINGS["latitude"]),
                "longitude": str(SETTINGS["longitude"]),
                "current_weather": "true",
            }
            async with http.get("https://api.open-meteo.com/v1/forecast", params=params) as resp:
                resp.raise_for_status()
                cw = (await resp.json())["current_weather"]
            temp = round(cw["temperature"])
            STATE["weather"] = f"{tr(city)} {_weather_icon(cw.get('weathercode', 0))} {'+' if temp > 0 else ''}{temp}°C"
            delay = 1800
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError) as e:
            log.info("Погода: %s", e or type(e).__name__)
        try:
            await asyncio.wait_for(wake.wait(), delay)
        except asyncio.TimeoutError:
            pass
        wake.clear()


async def geocode(http, name):
    params = {"name": name, "count": "1", "language": language()}
    async with http.get("https://geocoding-api.open-meteo.com/v1/search", params=params) as resp:
        resp.raise_for_status()
        results = (await resp.json()).get("results") or []
    return results[0] if results else None


async def latest_release(http):
    """(версія, посилання), якщо на GitHub є новіша версія, інакше None."""
    async with http.get(RELEASES, headers={"Accept": "application/vnd.github+json"}) as resp:
        if resp.status == 404:  # релізів ще немає
            return None
        resp.raise_for_status()
        data = await resp.json()
    version = data["tag_name"].lstrip("v")
    return (version, data["html_url"]) if _version(version) > _version(__version__) else None


def _version(text):
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])
