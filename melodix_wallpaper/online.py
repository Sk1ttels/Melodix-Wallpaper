"""Погода (open-meteo.com) та перевірка нових версій."""
import asyncio
import re

import aiohttp

from . import __version__
from .i18n import language, tr
from .state import SETTINGS, SSL_CONTEXT, STATE, log

RELEASES = "https://api.github.com/repos/Sk1ttels/Melodix-Wallpaper/releases/latest"


def new_session():
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=SSL_CONTEXT),
        timeout=aiohttp.ClientTimeout(total=8),
        headers={"User-Agent": f"MelodixWallpaper/{__version__}"},
        trust_env=True,
    )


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
