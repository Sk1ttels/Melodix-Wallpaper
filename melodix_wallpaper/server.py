"""Локальний сервер, з яким спілкується сторінка шпалер."""
import asyncio
import base64
import datetime
import threading
import time

from aiohttp import web

from . import lyrics, online
from .i18n import tr
from .state import SETTINGS, STATE, WEB_DIR, current_season, is_paused, log, save_settings

HOST = "127.0.0.1"
LOOK = {"theme": 4, "font": 4, "visualizer": 3}  # скільки варіантів має кожен
LIVE_INTERVAL = 1 / 40
PORT = 8768  # сталий порт потрібен, щоб localStorage сторінки не губився


class Server:
    def __init__(self, platform):
        self.platform = platform
        self.media = platform.Media()
        self.port = 0
        self.error = None
        self.ready = threading.Event()
        self.loop = asyncio.new_event_loop()
        self.http = None
        self.cover = ("", "")  # (ключ, data URI)
        self.weather_wake = None
        self.media_error = ""
        self.track = None  # (назва, виконавець, тривалість) поточної пісні
        self.progress = (0.0, 0.0, False)  # (позиція, коли виміряна, чи грає)

    @property
    def origin(self):
        return f"http://{HOST}:{self.port}"

    # --- запуск ---
    def start(self):
        threading.Thread(target=self._run, daemon=True, name="server").start()
        if not self.ready.wait(20) or self.error:
            raise RuntimeError(f"Локальний сервер не запустився: {self.error or 'тайм-аут'}")

    def _run(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._setup())
        except Exception as e:
            self.error = e
            self.ready.set()
            return
        self.ready.set()
        self.loop.run_forever()

    async def _setup(self):
        self.http = online.new_session()
        self.weather_wake = asyncio.Event()
        app = web.Application(middlewares=[self._guard])
        app.router.add_get("/", self._index)
        app.router.add_get("/api/now", self._now)
        app.router.add_get("/api/lyrics", self._lyrics)
        app.router.add_get("/api/control", self._control)
        app.router.add_get("/api/accent", self._accent)
        app.router.add_post("/api/look", self._look)
        app.router.add_get("/api/live", self._live)
        app.router.add_static("/fonts", WEB_DIR / "fonts")
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        for port in (PORT, 0):
            try:
                site = web.TCPSite(runner, HOST, port)
                await site.start()
                break
            except OSError:
                if port == 0:
                    raise
                log.warning("Порт %s зайнятий, беру вільний", port)
        self.port = site._server.sockets[0].getsockname()[1]
        self._weather_task = asyncio.create_task(online.weather_loop(self.http, self.weather_wake))

    def call(self, coro):
        """Виконати корутину в циклі сервера з іншого потоку."""
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def refresh_weather(self):
        self.loop.call_soon_threadsafe(self.weather_wake.set)

    @web.middleware
    async def _guard(self, request, handler):
        # Сторонні сайти в браузері не повинні керувати плеєром чи читати дані
        if request.host != f"{HOST}:{self.port}" or request.headers.get("Origin", self.origin) != self.origin \
                or request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            raise web.HTTPForbidden()
        resp = await handler(request)
        if resp.prepared:  # WebSocket уже завершився
            return resp
        resp.headers["Cache-Control"] = "no-store"
        return resp

    # --- обробники ---
    async def _index(self, request):
        return web.FileResponse(WEB_DIR / "index.html")

    async def media_info(self):
        info = await asyncio.wait_for(self.media.get_info(), 4)
        if not info:
            return {"active": False, "playing": False}
        self.progress = (info["position"], time.monotonic(), info["playing"])
        art = info.pop("art", None)
        key = f"{info['artist']} - {info['title']}|{art if isinstance(art, str) else bool(art)}"
        if key != self.cover[0]:
            cover = await self._load_cover(art)
            # Обкладинка може з'явитися трохи пізніше за назву, тож невдачу не кешуємо
            self.cover = (key if cover else "", cover)
        info["cover"] = self.cover[1]
        info["active"] = bool(info["title"])
        self.track = (info["title"], info["artist"], info["duration"]) if info["title"] else None
        return info

    async def _load_cover(self, art):
        try:
            if callable(art):
                data = await art()
            elif isinstance(art, str) and art.startswith("http"):
                async with self.http.get(art) as resp:
                    resp.raise_for_status()
                    data = await resp.read()
            else:
                return ""
        except Exception as e:
            log.info("Обкладинка: %s", e or type(e).__name__)
            return ""
        return "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else ""

    async def _now(self, request):
        paused = is_paused()
        tasks, STATE["new_tasks"] = STATE["new_tasks"], []
        reset, STATE["reset_offset_flag"] = STATE["reset_offset_flag"], False
        payload = {
            "paused": paused,
            "covered": STATE["covered"],
            # Обмеження, вище за частоту екрана, лише додавало б роботи
            "fps": SETTINGS["fps"] if SETTINGS["fps"] < STATE["refresh_rate"] - 1 else 0,
            "season": current_season(),
            "look": {k: SETTINGS[k] for k in LOOK},
            "new_tasks": tasks,
            "insets": STATE["insets"],
            "native_clicks": self.platform.NATIVE_CLICKS and not SETTINGS["windowed"],
            "can_like": self.platform.CAN_LIKE,
            "cpu": STATE["cpu_load"],
            "weather": STATE["weather"] or f"{tr(SETTINGS['city'])} • ...",
            "pomodoro": pomodoro_text(),
            "night": SETTINGS["auto_night"] and is_night(datetime.datetime.now()),
            "snow": SETTINGS["snow_enabled"],
            "frost": SETTINGS["frost_enabled"],
            "particles": SETTINGS["particles_enabled"],
            "ring": SETTINGS["ring_enabled"],
            "lyrics_rev": STATE["lyrics_rev"],
            "reset_offset": reset,
        }
        if not paused:
            try:
                payload.update(await self.media_info())
                self.media_error = ""
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"
                if msg != self.media_error:
                    self.media_error = msg
                    log.warning("Не вдалося опитати Spotify: %s", msg)
                payload.update(active=False, playing=False)
        return web.json_response(payload)

    async def _lyrics(self, request):
        try:
            duration = float(request.query.get("duration", "0"))
        except ValueError:
            duration = 0.0
        q = request.query
        return web.json_response(await lyrics.find(self.http, q.get("title", ""), q.get("artist", ""), duration))

    async def control(self, action, pos=0.0):
        try:
            if action == "like":
                if self.platform.CAN_LIKE:
                    await self.loop.run_in_executor(None, self.platform.like)
            else:
                await self.media.control(action, max(0.0, pos))
            return True
        except Exception as e:
            log.warning("Команда %s: %s", action, e)
            return False

    async def _control(self, request):
        try:
            pos = float(request.query.get("pos", "0"))
        except ValueError:
            raise web.HTTPBadRequest()
        return web.json_response({"ok": await self.control(request.query.get("action", ""), pos)})

    async def _accent(self, request):
        if SETTINGS["accent_sync"] and self.platform.CAN_ACCENT:
            try:
                rgb = [min(255, max(0, int(request.query[c]))) for c in "rgb"]
            except (KeyError, ValueError):
                raise web.HTTPBadRequest()
            await self.loop.run_in_executor(None, self.platform.set_accent, *rgb)
        return web.json_response({"ok": True})

    async def _look(self, request):
        """Тема, шрифт і візуалізатор, змінені кнопками на самій сторінці."""
        data = await request.json()
        for key, count in LOOK.items():
            if type(data.get(key)) is int and 0 <= data[key] < count:
                SETTINGS[key] = data[key]
        save_settings()
        return web.json_response({"ok": True})

    async def _live(self, request):
        """Потік того, що має рухатися плавно: звук, курсор, кліки."""
        ws = web.WebSocketResponse()
        await ws.prepare(request)

        async def send():
            while not ws.closed:
                if is_paused() or STATE["covered"]:
                    await asyncio.sleep(0.2)
                    continue
                burst, STATE["click_burst"] = STATE["click_burst"], None
                await ws.send_json({"bass": STATE["bass"], "kick": STATE["kick"], "spectrum": STATE["spectrum"],
                                    "cursor": STATE["cursor"], "down": STATE["mouse_down"], "click": burst})
                await asyncio.sleep(LIVE_INTERVAL)

        sender = asyncio.create_task(send())
        try:
            async for _ in ws:
                pass
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
        return ws

    def position(self):
        """Де зараз пісня, у секундах."""
        position, stamp, playing = self.progress
        return position + (time.monotonic() - stamp if playing else 0.0)


def is_night(now):
    return now.hour < 7 or (now.hour, now.minute) >= (22, 30)


def pomodoro_text():
    if not STATE["pomodoro_active"]:
        return ""
    rem = STATE["pomodoro_end"] - time.time()
    if rem <= 0:
        work = STATE["pomodoro_mode"] == "break"
        STATE["pomodoro_mode"] = "work" if work else "break"
        rem = (25 if work else 5) * 60
        STATE["pomodoro_end"] = time.time() + rem
    label = tr("ФОКУС" if STATE["pomodoro_mode"] == "work" else "ПЕРЕРВА")
    return f"{label} {int(rem // 60):02d}:{int(rem % 60):02d}"
