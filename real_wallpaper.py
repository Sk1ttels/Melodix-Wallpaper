import asyncio
import colorsys
import datetime
import io
import os
import re
import time
import ctypes
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
from winrt.windows.storage.streams import DataReader

# Компенсація затримки Windows Media Session + оновлення шпалер
LYRICS_OFFSET = 1.2

WALLPAPER_PATH = os.path.abspath("current_spotify_wallpaper.jpg")

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()
SCREEN_W = user32.GetSystemMetrics(0)
SCREEN_H = user32.GetSystemMetrics(1)

DAYS_UA = ["Понеділок", "Вівторок", "Середа", "Четвер", "П’ятниця", "Субота", "Неділя"]
MONTHS_UA = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"
]

def load_font(size, style="regular"):
    font_map = {
        "impact": "impact.ttf",
        "black": "seguibl.ttf",
        "bold": "segoeuib.ttf",
        "semibold": "seguisb.ttf",
        "regular": "segoeui.ttf"
    }
    font_path = os.path.join(os.environ["WINDIR"], "Fonts", font_map.get(style, "segoeui.ttf"))
    try:
        return ImageFont.truetype(font_path, size)
    except Exception:
        return ImageFont.load_default()

# Масивний шрифт для центрального слова/фрази (як на скріншоті)
FONT_HERO_BASE = "impact"
FONT_SUB_LINE = load_font(34, "semibold")

# Нижній лівий міні-плеєр
FONT_MINI_TITLE = load_font(26, "bold")
FONT_MINI_ARTIST = load_font(20, "regular")
FONT_MINI_TIMER = load_font(16, "semibold")

# Нижній правий віджет дати та часу
FONT_CLOCK = load_font(86, "bold")
FONT_DATE = load_font(26, "semibold")

cached_track_key = ""
cached_lyrics = []
cached_base_bg = None
cached_cover_thumb = None
cached_accent_color = (255, 200, 120)
cached_soft_color = (230, 215, 195)

def format_time(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"

def extract_accent_colors(cover_img):
    if not cover_img:
        return (255, 200, 125), (225, 215, 200)
    small = cover_img.resize((32, 32), Image.Resampling.BILINEAR).convert("RGB")
    best_rgb = (255, 200, 125)
    best_score = -1.0

    for r, g, b in small.getdata():
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if v > 0.30 and s > 0.22:
            score = s * 1.5 + v
            if score > best_score:
                best_score = score
                best_rgb = (r, g, b)

    h, s, v = colorsys.rgb_to_hsv(best_rgb[0] / 255.0, best_rgb[1] / 255.0, best_rgb[2] / 255.0)
    bright_v = max(0.92, v)
    bright_s = min(0.72, max(0.38, s))
    ar, ag, ab = colorsys.hsv_to_rgb(h, bright_s, bright_v)
    accent = (int(ar * 255), int(ag * 255), int(ab * 255))

    sr, sg, sb = colorsys.hsv_to_rgb(h, bright_s * 0.45, 0.90)
    soft = (int(sr * 255), int(sg * 255), int(sb * 255))
    return accent, soft

def parse_lrc_karaoke(lrc_text, total_duration):
    raw_lines = []
    line_pattern = re.compile(r"\[(\d{2}):(\d{2})\.(\d{2,3})\](.*)")
    word_tag_pattern = re.compile(r"<(\d{2}):(\d{2})\.(\d{2,3})>([^<]*)")

    for line in lrc_text.splitlines():
        m = line_pattern.match(line.strip())
        if not m:
            continue
        mins, secs, ms, content = m.groups()
        start_t = int(mins) * 60 + int(secs) + int(ms.ljust(3, "0")) / 1000.0
        content = content.strip()
        if not content:
            continue

        word_matches = list(word_tag_pattern.finditer(content))
        if word_matches:
            words = []
            for wm in word_matches:
                w_m, w_s, w_ms, w_txt = wm.groups()
                w_t = int(w_m) * 60 + int(w_s) + int(w_ms.ljust(3, "0")) / 1000.0
                for part in w_txt.strip().split():
                    words.append([w_t, part])
            clean_line = " ".join(w[1] for w in words)
            raw_lines.append({"time": start_t, "text": clean_line, "words": words, "has_word_tags": True})
        else:
            clean_line = re.sub(r"<[^>]+>", "", content).strip()
            if clean_line:
                raw_lines.append({"time": start_t, "text": clean_line, "words": [], "has_word_tags": False})

    for idx, item in enumerate(raw_lines):
        if item["has_word_tags"]:
            continue
        start_t = item["time"]
        if idx + 1 < len(raw_lines):
            next_t = raw_lines[idx + 1]["time"]
        else:
            next_t = total_duration if total_duration > start_t else start_t + 4.0

        sing_duration = min(max(1.2, (next_t - start_t) * 0.85), 6.5)
        tokens = item["text"].split()
        total_chars = sum(max(1, len(tok)) for tok in tokens)

        cur_t = start_t
        words = []
        for tok in tokens:
            words.append([cur_t, tok])
            step = sing_duration * (max(1, len(tok)) / total_chars)
            cur_t += step
        item["words"] = words

    return raw_lines

def fetch_best_lyrics(title, artist, duration):
    try:
        search_url = f"https://lrclib.net/api/search?track_name={requests.utils.quote(title)}&artist_name={requests.utils.quote(artist)}"
        r = requests.get(search_url, timeout=4)
        if r.status_code == 200:
            results = r.json()
            synced_candidates = [x for x in results if x.get("syncedLyrics")]
            if synced_candidates:
                if duration > 0:
                    synced_candidates.sort(key=lambda x: abs((x.get("duration") or duration) - duration))
                return parse_lrc_karaoke(synced_candidates[0]["syncedLyrics"], duration)

        get_url = f"https://lrclib.net/api/get?track_name={requests.utils.quote(title)}&artist_name={requests.utils.quote(artist)}"
        r2 = requests.get(get_url, timeout=4)
        if r2.status_code == 200:
            data = r2.json()
            if data.get("syncedLyrics"):
                return parse_lrc_karaoke(data["syncedLyrics"], duration)
            elif data.get("plainLyrics"):
                return [{"time": 0.0, "text": l.strip(), "words": []} for l in data["plainLyrics"].splitlines() if l.strip()]
    except Exception:
        pass
    return []

def set_windows_wallpaper(image_path):
    ctypes.windll.user32.SystemParametersInfoW(20, 0, image_path, 3)

# Темний атмосферний фон із кольоровим підсвічуванням знизу (як на референсі)
def build_base_background(cover_img, accent_color):
    if cover_img:
        bg = cover_img.resize((SCREEN_W, SCREEN_H), Image.Resampling.BILINEAR)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=110))
        # Глибоке затемнення центру та верху для кінематографічного контрасту
        dark_overlay = Image.new("RGBA", (SCREEN_W, SCREEN_H), (8, 8, 12, 185))
        bg = Image.alpha_composite(bg.convert("RGBA"), dark_overlay)
    else:
        bg = Image.new("RGBA", (SCREEN_W, SCREEN_H), (12, 12, 16, 255))

    # М'яке кольорове світіння знизу екрана та тонка неонова смужка біля низу
    glow_layer = Image.new("RGBA", (SCREEN_W, SCREEN_H), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow_layer)
    r, g, b = accent_color
    g_draw.ellipse(
        (-int(SCREEN_W * 0.1), int(SCREEN_H * 0.72), int(SCREEN_W * 1.1), int(SCREEN_H * 1.25)),
        fill=(r, g, b, 55)
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=90))
    bg = Image.alpha_composite(bg, glow_layer)

    # Тонка світла лінія над панеллю задач
    line_draw = ImageDraw.Draw(bg)
    line_y = SCREEN_H - 54
    line_draw.rectangle((0, line_y, SCREEN_W, line_y + 2), fill=(r, g, b, 90))

    return bg.convert("RGB")

def build_cover_thumb(cover_img, size=68):
    if not cover_img:
        return None
    art = cover_img.resize((size, size), Image.Resampling.LANCZOS).convert("RGBA")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size, size), radius=12, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(art, (0, 0), mask)
    return out

def generate_wallpaper(title, artist, base_bg, cover_thumb, lyrics, current_pos, duration, is_playing, accent_color, soft_color):
    bg = base_bg.copy() if base_bg else Image.new("RGB", (SCREEN_W, SCREEN_H), (12, 12, 16))
    rgba_canvas = bg.convert("RGBA")

    synced_pos = current_pos + (LYRICS_OFFSET if is_playing else 0.0)
    active_line_idx = -1
    active_word_idx = -1
    has_timestamps = any(item["time"] > 0 for item in lyrics)

    if has_timestamps:
        for i, item in enumerate(lyrics):
            if synced_pos >= item["time"]:
                active_line_idx = i
            else:
                break

        if 0 <= active_line_idx < len(lyrics):
            words = lyrics[active_line_idx]["words"]
            for wi, (wt, _) in enumerate(words):
                if synced_pos >= wt:
                    active_word_idx = wi
                else:
                    break

    # --- 1. ВЕЛИКИЙ ЦЕНТРАЛЬНИЙ ТЕКСТ ІЗ НЕОНОВИМ СВІТІННЯМ (як на скріншоті) ---
    hero_text = ""
    sub_text = ""

    if not lyrics:
        hero_text = title.upper()
        sub_text = artist
    elif has_timestamps and 0 <= active_line_idx < len(lyrics):
        current_item = lyrics[active_line_idx]
        if current_item["words"] and 0 <= active_word_idx < len(current_item["words"]):
            # Показуємо активне слово великими літерами (як "ПОЛ-ЛИТРА" на скріншоті)
            raw_word = current_item["words"][active_word_idx][1]
            # Очищаємо зайві розділові знаки по краях, залишаючи дефіси/апострофи всередині
            hero_text = raw_word.strip(".,!?;:\"'()[]").upper() or raw_word.upper()
        else:
            hero_text = current_item["text"].upper()

        # Нижче показуємо повний поточний рядок меншим напівпрозорим шрифтом для контексту
        sub_text = current_item["text"]
    else:
        hero_text = title.upper()
        sub_text = lyrics[0]["text"] if lyrics else ""

    if hero_text:
        # Автоматично підбираємо розмір шрифту, щоб слово завжди влазило по ширині екрана
        font_size = int(SCREEN_H * 0.145)
        hero_font = load_font(font_size, FONT_HERO_BASE)
        temp_draw = ImageDraw.Draw(rgba_canvas)
        bbox = temp_draw.textbbox((0, 0), hero_text, font=hero_font)
        text_w = bbox[2] - bbox[0]
        max_w = int(SCREEN_W * 0.84)

        while text_w > max_w and font_size > 48:
            font_size -= 8
            hero_font = load_font(font_size, FONT_HERO_BASE)
            bbox = temp_draw.textbbox((0, 0), hero_text, font=hero_font)
            text_w = bbox[2] - bbox[0]

        text_h = bbox[3] - bbox[1]
        hero_x = (SCREEN_W - text_w) // 2 - bbox[0]
        hero_y = int(SCREEN_H * 0.36) - text_h // 2 - bbox[1]

        # Шар для світіння (Glow) навколо центрального слова
        glow_txt_layer = Image.new("RGBA", (SCREEN_W, SCREEN_H), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow_txt_layer)
        r, g, b = accent_color
        glow_draw.text((hero_x, hero_y), hero_text, font=hero_font, fill=(r, g, b, 210))
        glow_txt_layer = glow_txt_layer.filter(ImageFilter.GaussianBlur(radius=22))
        rgba_canvas = Image.alpha_composite(rgba_canvas, glow_txt_layer)

        # Чіткий основний текст поверх світіння
        main_draw = ImageDraw.Draw(rgba_canvas)
        main_draw.text((hero_x, hero_y + 4), hero_text, font=hero_font, fill=(0, 0, 0, 140))
        main_draw.text((hero_x, hero_y), hero_text, font=hero_font, fill=(r, g, b, 255))

        # Повний рядок пісні делікатно під головним словом
        if sub_text and sub_text.upper() != hero_text:
            short_sub = sub_text if len(sub_text) <= 55 else sub_text[:54] + "…"
            sub_bbox = main_draw.textbbox((0, 0), short_sub, font=FONT_SUB_LINE)
            sub_w = sub_bbox[2] - sub_bbox[0]
            sub_x = (SCREEN_W - sub_w) // 2 - sub_bbox[0]
            sub_y = hero_y + text_h + 48
            main_draw.text((sub_x, sub_y), short_sub, font=FONT_SUB_LINE, fill=(soft_color[0], soft_color[1], soft_color[2], 145))

    # --- 2. НИЖНІЙ ЛІВИЙ КУТ: ОБКЛАДИНКА, НАЗВА ТРЕКУ ТА СМУЖКА ПРОГРЕСУ ---
    bottom_margin = 76  # Відступ вище панелі задач Windows
    left_margin = int(SCREEN_W * 0.03)
    thumb_size = 68

    card_y = SCREEN_H - bottom_margin - thumb_size
    text_start_x = left_margin

    if cover_thumb:
        rgba_canvas.paste(cover_thumb, (left_margin, card_y), cover_thumb)
        text_start_x = left_margin + thumb_size + 18

    draw = ImageDraw.Draw(rgba_canvas)

    short_title = title if len(title) <= 32 else title[:31] + "…"
    short_artist = artist if len(artist) <= 36 else artist[:35] + "…"

    draw.text((text_start_x, card_y + 2), short_title, font=FONT_MINI_TITLE, fill=(255, 255, 255, 240))
    draw.text((text_start_x, card_y + 33), short_artist, font=FONT_MINI_ARTIST, fill=(soft_color[0], soft_color[1], soft_color[2], 190))

    # Компактна смужка прогресу та таймер під назвою
    bar_w = 240
    bar_y = card_y + 62
    draw.rounded_rectangle((text_start_x, bar_y, text_start_x + bar_w, bar_y + 4), radius=2, fill=(255, 255, 255, 45))
    if duration > 0:
        fill_w = int(bar_w * min(1.0, max(0.0, current_pos / duration)))
        if fill_w > 0:
            draw.rounded_rectangle((text_start_x, bar_y, text_start_x + fill_w, bar_y + 4), radius=2, fill=(accent_color[0], accent_color[1], accent_color[2], 230))

    timer_str = f"{format_time(current_pos)} / {format_time(duration)}" + ("" if is_playing else " • Пауза")
    draw.text((text_start_x + bar_w + 12, bar_y - 7), timer_str, font=FONT_MINI_TIMER, fill=(200, 200, 215, 175))

    # --- 3. НИЖНІЙ ПРАВИЙ КУТ: ДАТА ТА ЧАС ---
    now = datetime.datetime.now()
    time_str = now.strftime("%H:%M")
    date_str = f"{DAYS_UA[now.weekday()]}, {now.day} {MONTHS_UA[now.month - 1]}"

    right_margin = int(SCREEN_W * 0.035)

    date_bbox = draw.textbbox((0, 0), date_str, font=FONT_DATE)
    date_w = date_bbox[2] - date_bbox[0]
    date_h = date_bbox[3] - date_bbox[1]

    time_bbox = draw.textbbox((0, 0), time_str, font=FONT_CLOCK)
    time_w = time_bbox[2] - time_bbox[0]
    time_h = time_bbox[3] - time_bbox[1]

    # Дата в самому низу справа, час — прямо над датою
    date_x = SCREEN_W - right_margin - date_w - date_bbox[0]
    date_y = SCREEN_H - bottom_margin - date_h - date_bbox[1]

    time_x = SCREEN_W - right_margin - time_w - time_bbox[0]
    time_y = date_y - 16 - time_h - time_bbox[1]

    draw.text((time_x, time_y + 3), time_str, font=FONT_CLOCK, fill=(0, 0, 0, 120))
    draw.text((time_x, time_y), time_str, font=FONT_CLOCK, fill=(255, 255, 255, 235))

    draw.text((date_x, date_y + 2), date_str, font=FONT_DATE, fill=(0, 0, 0, 100))
    draw.text((date_x, date_y), date_str, font=FONT_DATE, fill=(soft_color[0], soft_color[1], soft_color[2], 200))

    rgba_canvas.convert("RGB").save(WALLPAPER_PATH, "JPEG", quality=92)
    set_windows_wallpaper(WALLPAPER_PATH)

async def get_spotify_session():
    sessions = await MediaManager.request_async()
    for s in sessions.get_sessions():
        if "spotify" in s.source_app_user_model_id.lower():
            return s
    return None

async def main_loop():
    global cached_track_key, cached_lyrics, cached_base_bg, cached_cover_thumb, cached_accent_color, cached_soft_color
    last_rendered_state = None
    last_pos_sync = 0.0
    last_sync_time = time.time()

    while True:
        try:
            session = await get_spotify_session()
            if session:
                info = await session.try_get_media_properties_async()
                playback = session.get_playback_info()
                timeline = session.get_timeline_properties()

                title = info.title or ""
                artist = info.artist or ""
                raw_pos = timeline.position.total_seconds()
                dur = timeline.end_time.total_seconds()
                is_playing = (playback.playback_status == 4)

                if raw_pos != last_pos_sync:
                    last_pos_sync = raw_pos
                    last_sync_time = time.time()
                
                current_pos = raw_pos + (time.time() - last_sync_time if is_playing else 0.0)
                if dur > 0:
                    current_pos = min(dur, current_pos)

                track_key = f"{artist} - {title}"
                if track_key != cached_track_key and title:
                    cached_track_key = track_key
                    last_pos_sync = raw_pos
                    last_sync_time = time.time()
                    cached_lyrics = fetch_best_lyrics(title, artist, dur)

                    cover_img = None
                    if info.thumbnail:
                        stream = await info.thumbnail.open_read_async()
                        if stream.size > 0:
                            reader = DataReader(stream)
                            await reader.load_async(stream.size)
                            buf = bytearray(stream.size)
                            reader.read_bytes(buf)
                            cover_img = Image.open(io.BytesIO(buf))
                    
                    cached_accent_color, cached_soft_color = extract_accent_colors(cover_img)
                    cached_base_bg = build_base_background(cover_img, cached_accent_color)
                    cached_cover_thumb = build_cover_thumb(cover_img, size=68)

                synced_pos = current_pos + (LYRICS_OFFSET if is_playing else 0.0)
                active_line_idx = -1
                active_word_idx = -1

                for i, item in enumerate(cached_lyrics):
                    if synced_pos >= item["time"]:
                        active_line_idx = i

                if 0 <= active_line_idx < len(cached_lyrics):
                    words = cached_lyrics[active_line_idx]["words"]
                    for wi, (wt, _) in enumerate(words):
                        if synced_pos >= wt:
                            active_word_idx = wi

                now_minute = datetime.datetime.now().strftime("%H:%M")
                timer_bucket = int(current_pos) // 3
                current_state = (cached_track_key, active_line_idx, active_word_idx, now_minute, timer_bucket, is_playing)

                if title and current_state != last_rendered_state:
                    last_rendered_state = current_state
                    generate_wallpaper(
                        title, artist, cached_base_bg, cached_cover_thumb, cached_lyrics,
                        current_pos, dur, is_playing, cached_accent_color, cached_soft_color
                    )

        except Exception:
            pass

        await asyncio.sleep(0.2)

if __name__ == "__main__":
    asyncio.run(main_loop())