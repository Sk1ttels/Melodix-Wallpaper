import base64
from pathlib import Path
from aiohttp import web
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
from winrt.windows.storage.streams import DataReader

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"
HOST = "127.0.0.1"
PORT = 8768


async def get_spotify_info():
    sessions = await MediaManager.request_async()
    target_session = None
    for s in sessions.get_sessions():
        if "spotify" in s.source_app_user_model_id.lower():
            target_session = s
            break

    if not target_session:
        return {"playing": False}

    info = await target_session.try_get_media_properties_async()
    playback = target_session.get_playback_info()
    timeline = target_session.get_timeline_properties()

    thumb_b64 = ""
    if info.thumbnail:
        stream = await info.thumbnail.open_read_async()
        size = stream.size
        if size > 0:
            reader = DataReader(stream)
            await reader.load_async(size)
            buf = bytearray(size)
            reader.read_bytes(buf)
            thumb_b64 = "data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")

    return {
        "playing": playback.playback_status == 4,
        "title": info.title,
        "artist": info.artist,
        "album": info.album_title,
        "position": timeline.position.total_seconds(),
        "duration": timeline.end_time.total_seconds(),
        "cover": thumb_b64,
    }


async def handle_now_playing(request):
    try:
        data = await get_spotify_info()
        return web.json_response(data, headers={"Access-Control-Allow-Origin": "*"})
    except Exception as e:
        return web.json_response({"playing": False, "error": str(e)}, headers={"Access-Control-Allow-Origin": "*"})


async def handle_index(request):
    if INDEX_FILE.exists():
        return web.FileResponse(INDEX_FILE)
    return web.json_response({"error": "index.html not found"}, status=404, headers={"Access-Control-Allow-Origin": "*"})


async def handle_not_found(request):
    return web.json_response(
        {"error": "Not found", "path": request.path},
        status=404,
        headers={"Access-Control-Allow-Origin": "*"},
    )


app = web.Application()
app.router.add_get("/", handle_index)
app.router.add_get("/api/now", handle_now_playing)
app.router.add_route("*", "/{tail:.*}", handle_not_found)

if __name__ == "__main__":
    print(f"Сервер запущено! Відкрий в браузері або Lively Wallpaper: http://{HOST}:{PORT}")
    web.run_app(app, host=HOST, port=PORT)