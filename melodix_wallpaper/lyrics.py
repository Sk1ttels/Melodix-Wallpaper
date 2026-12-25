"""Пошук тексту пісні: власні файли → кеш → lrclib.net → додаткові джерела."""
import asyncio
import hashlib
import json
import re
import time
import unicodedata
from difflib import SequenceMatcher

import aiohttp

from .state import LYRICS_CACHE_DIR, LYRICS_DIR, SETTINGS, log

LRCLIB = "https://lrclib.net/api/"
NETEASE = "https://music.163.com/api/"
OVH = "https://api.lyrics.ovh/v1/"
CACHE_LIMIT = 2000
PLAIN_TTL = 7 * 86400
SYNC_TOLERANCE = 6  # секунд різниці, за якої таймінг ще підходить цьому запису

TIME_TAG = re.compile(r"\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\]")
VERSION_WORDS = (r"remaster(?:ed)?|live|radio edit|edit|version|mono|stereo|deluxe|bonus|explicit|acoustic|remix|mix"
                 r"|single|album|original|demo|наживо|ремастер|версія|версия")
TRANSLIT = dict(zip("абвгґдеєжзиіїйклмнопрстуфхцчшщьюяёыэъ",
                    "a b v h g d e ie zh z y i i i k l m n o p r s t u f kh ts ch sh shch - iu ia e y e -".split()))


def _empty(**extra):
    return {"synced": "", "plain": "", "instrumental": False, "retry": False, **extra}


# --- порівняння назв ---
def clean_title(title):
    """Назва без «feat.», «Remastered 2011», «Live» тощо."""
    text = re.sub(r"[(\[](?:feat|ft|with|за участ|" + VERSION_WORDS + r")\b.*?[)\]]", "", title, flags=re.I)
    text = re.sub(r"\s+(?:feat|ft)\.?\s.*$", "", text, flags=re.I)
    text = re.sub(r"\s+[-–—]\s+[^-–—]*\b(?:" + VERSION_WORDS + r")\b.*$", "", text, flags=re.I)
    return text.strip() or title


def artists_of(artist):
    parts = re.split(r"\s*(?:,|;|&|\bfeat\b\.?|\bft\b\.?|\s[xх]\s)\s*", artist, flags=re.I)
    return [p for p in parts if p] or [artist]


def _norm(text):
    text = "".join(TRANSLIT.get(c, c).replace("-", "") for c in text.casefold())
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def _alike(a, b):
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def match_score(title, artist, found_title, found_artist):
    """0…1: наскільки знайдений запис — це справді та сама пісня."""
    wanted = clean_title(title)
    names = {found_title, clean_title(found_title)}
    # Часто назву в базі пишуть як «Виконавець - Назва»
    names |= {clean_title(part) for part in re.split(r"\s*[-–—]\s+", found_title)[1:]}
    title_score = max(max(_alike(wanted, n), _alike(title, n)) for n in names)
    ours, theirs = artists_of(artist) + [artist], artists_of(found_artist) + [found_artist]
    artist_score = max(_alike(x, y) for x in ours for y in theirs)
    return min(title_score, artist_score)


# --- тексти ---
def is_synced(text):
    return len(TIME_TAG.findall(text or "")) >= 4


def strip_times(text):
    lines = (re.sub(r"<[^>]*>", "", TIME_TAG.sub("", line)).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line and not re.match(r"\[\w+:.*\]$", line))


def choose(items, title, artist, duration):
    """Найкращий із кандидатів {title, artist, duration, synced, plain, instrumental} або None."""
    best = None
    for item in items:
        score = match_score(title, artist, item["title"], item["artist"])
        if score < 0.78:
            continue
        gap = abs(item["duration"] - duration) if duration > 0 and item["duration"] else 0
        fits = is_synced(item["synced"]) and gap <= SYNC_TOLERANCE
        has_text = bool(item["synced"] or item["plain"])
        if not has_text and not (item["instrumental"] and gap <= SYNC_TOLERANCE):
            continue
        rank = (fits, has_text, round(score, 1), -gap)
        if best is None or rank > best[0]:
            best = (rank, item, fits)
    if best is None:
        return None
    _, item, fits = best
    if fits:
        return _empty(synced=item["synced"], plain=item["plain"])
    if item["synced"] or item["plain"]:
        # Таймінг від іншого запису лише збивав би, тож беремо самі слова
        return _empty(plain=item["plain"] or strip_times(item["synced"]))
    return _empty(instrumental=True)


# --- джерела ---
class SourceError(Exception):
    """Джерело не відповіло: це не означає, що тексту немає."""


async def _get(http, url, params=None, attempts=3):
    for attempt in range(attempts):
        wait = 1.5 * (attempt + 1)
        try:
            async with http.get(url, params=params) as resp:
                if resp.status == 404:
                    return None
                if resp.status == 200:
                    return await resp.json(content_type=None)
                reason = f"HTTP {resp.status}"
                if resp.status == 429 and resp.headers.get("Retry-After", "").isdigit():
                    wait = min(10, int(resp.headers["Retry-After"]))
                elif resp.status < 500 and resp.status != 429:
                    raise SourceError(reason)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            reason = str(e) or type(e).__name__
        if attempt + 1 < attempts:
            await asyncio.sleep(wait)
    raise SourceError(reason)


async def _lrclib(http, title, artist, duration):
    def items(data):
        data = [data] if isinstance(data, dict) else data or []
        return [{"title": x.get("trackName") or "", "artist": x.get("artistName") or "", "duration": x.get("duration") or 0,
                 "synced": x.get("syncedLyrics") or "", "plain": x.get("plainLyrics") or "",
                 "instrumental": bool(x.get("instrumental"))} for x in data]

    clean, main = clean_title(title), artists_of(artist)[0]
    queries = [("get", {"track_name": title, "artist_name": artist, "duration": str(round(duration))}),
               ("search", {"track_name": clean, "artist_name": main}),
               ("search", {"q": f"{main} {clean}"}),
               ("search", {"track_name": clean})]
    pool, best = [], None
    for endpoint, params in queries:
        pool += items(await _get(http, LRCLIB + endpoint, params))
        best = choose(pool, title, artist, duration)
        if best and best["synced"]:
            break
    return best


async def _netease(http, title, artist, duration):
    query = f"{artists_of(artist)[0]} {clean_title(title)}"
    data = await _get(http, NETEASE + "search/get", {"s": query, "type": "1", "limit": "10"}, attempts=1)
    songs = ((data or {}).get("result") or {}).get("songs") or []
    found = []
    for song in songs:
        names = ", ".join(a.get("name") or "" for a in song.get("artists") or [])
        length = (song.get("duration") or 0) / 1000
        if match_score(title, artist, song.get("name") or "", names) < 0.78 or duration > 0 and abs(length - duration) > SYNC_TOLERANCE:
            continue
        data = await _get(http, NETEASE + "song/lyric", {"id": str(song["id"]), "lv": "1"}, attempts=1)
        text = ((data or {}).get("lrc") or {}).get("lyric") or ""
        # Рядки «作词 : …» — це автори, а не слова пісні
        text = "\n".join(line for line in text.splitlines() if not re.search(r"\]\s*[^\]:：]{0,24}[\u4e00-\u9fff][^:：]{0,12}\s*[:：]", line))
        if len(strip_times(text).splitlines()) >= 4:
            synced = is_synced(text)
            found.append({"title": song["name"], "artist": names, "duration": length, "instrumental": False,
                          "synced": text if synced else "", "plain": strip_times(text)})
        if len(found) == 2:
            break
    return choose(found, title, artist, duration)


async def _ovh(http, title, artist, duration):
    from urllib.parse import quote
    data = await _get(http, f"{OVH}{quote(artists_of(artist)[0], safe='')}/{quote(clean_title(title), safe='')}", attempts=1)
    text = re.sub(r"^Paroles de la chanson.*\n?", "", (data or {}).get("lyrics") or "").strip()
    return _empty(plain=text) if len(text.splitlines()) >= 4 else None


async def _search(http, title, artist, duration):
    sources = [_lrclib] + ([_netease, _ovh] if SETTINGS["extra_sources"] else [])
    best, failed = None, False
    for source in sources:
        if best and (best["synced"] or best["instrumental"] or source is _ovh):
            break
        try:
            found = await source(http, title, artist, duration)
        except SourceError as e:
            log.info("Текст, %s: %s", source.__name__.strip("_"), e)
            # Лише основне джерело варте повтору
            failed = failed or source is _lrclib
            continue
        if found and (best is None or found["synced"]):
            best = found
    return dict(best or _empty(), retry=failed and not (best and best["synced"]))


# --- власні тексти й кеш ---
def custom_path(title, artist):
    safe = re.sub(r'[\\/*?:"<>|\x00-\x1f]', "", f"{artist} - {title}").strip()
    # Файлові системи обмежують ім'я 255 байтами, кирилиця займає по два
    safe = safe.encode("utf-8")[:240].decode("utf-8", "ignore")
    return LYRICS_DIR / f"{safe}.lrc"


def read_custom(title, artist):
    path = custom_path(title, artist)
    try:
        return path.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as e:
        log.warning("Не вдалося прочитати %s: %s", path, e)
        return ""


def save_custom(title, artist, text):
    """Порожній текст повертає автоматичний пошук."""
    path = custom_path(title, artist)
    if text.strip():
        path.write_text(text.strip() + "\n", encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def as_result(text):
    return _empty(synced=text) if TIME_TAG.search(text) else _empty(plain=text)


def _cache_path(title, artist, duration):
    key = f"{artist}\n{title}\n{int(duration)}".lower()
    return LYRICS_CACHE_DIR / ("2-" + hashlib.sha1(key.encode()).hexdigest() + ".json")


def _read_cache(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return _empty(**{k: data[k] for k in ("synced", "plain", "instrumental")}), time.time() - path.stat().st_mtime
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


async def find(http, title, artist, duration):
    custom = read_custom(title, artist)
    if custom:
        return as_result(custom)
    path = _cache_path(title, artist, duration)
    cached, age = _read_cache(path)
    # Текст без таймінгу час від часу перепитуємо: синхронізований міг з'явитися
    if cached and (cached["synced"] or age < PLAIN_TTL):
        return cached
    found = await _search(http, title, artist, duration)
    if found["retry"]:
        return cached or found
    if found["synced"] or found["plain"] or found["instrumental"]:
        _write_cache(path, found)
        return found
    return cached or found
