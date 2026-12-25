"""Аналіз звуку, який зараз грає в системі (loopback)."""
import sys
import time
import warnings

import numpy as np

from .state import NUM_BARS, STATE, is_paused, log

RATE = 44100
BLOCK = 1024


def _silence():
    STATE["bass"] = STATE["kick"] = 0.0
    STATE["spectrum"] = [0.0] * NUM_BARS


def _find_loopback(sc):
    if sys.platform == "darwin":
        # macOS не віддає системний звук без віртуального пристрою на кшталт BlackHole
        for mic in sc.all_microphones():
            if any(n in mic.name.lower() for n in ("blackhole", "loopback", "soundflower")):
                return mic
        return None
    speaker = str(sc.default_speaker().id)
    if sys.platform.startswith("linux"):
        speaker += ".monitor"  # так PulseAudio / PipeWire називають запис виходу
    return sc.get_microphone(id=speaker, include_loopback=True)


def _speaker_id(sc):
    return None if sys.platform == "darwin" else str(sc.default_speaker().id)


def _capture(sc, mic):
    edges = np.geomspace(35, 14000, NUM_BARS + 1)
    freqs = np.fft.rfftfreq(BLOCK, 1.0 / RATE)
    window = np.hanning(BLOCK)
    sub_mask = (freqs >= 35) & (freqs <= 120)
    band = np.digitize(freqs, edges) - 1
    in_band = (band >= 0) & (band < NUM_BARS)
    band = band[in_band]
    per_band = np.maximum(1, np.bincount(band, minlength=NUM_BARS))
    boost = 1.0 + np.arange(NUM_BARS) / NUM_BARS * 2.8
    history, idx = [1.0] * 45, 0
    bass = kick = 0.0
    bars = np.zeros(NUM_BARS)
    speaker, next_check = _speaker_id(sc), time.monotonic() + 5

    with mic.recorder(samplerate=RATE, channels=1, blocksize=BLOCK) as rec:
        while STATE["running"]:
            if time.monotonic() > next_check:
                next_check = time.monotonic() + 5
                if _speaker_id(sc) != speaker:
                    return  # користувач перемкнув навушники / колонки
            if is_paused() or STATE["covered"]:
                _silence()
                time.sleep(0.25)
                continue
            # record() чекає на дані, опитуючи систему щомілісекунди, тож більшу частину блоку просто спимо
            time.sleep(BLOCK / RATE * 0.75)
            data = rec.record(numframes=BLOCK)
            if data is None or len(data) != BLOCK:
                continue

            fft = np.abs(np.fft.rfft(data[:, 0] * window))
            raw = float(np.percentile(fft[sub_mask], 85))
            history[idx] = max(0.25, raw)
            idx = (idx + 1) % len(history)
            avg, peak = sum(history) / len(history), max(history)

            norm = min(1.0, (raw / (peak * 0.92 + 0.05)) ** 1.35)
            raw_kick = min(1.0, max(0.0, (raw / (avg + 0.05) - 1.15) * 1.45)) if raw > 0.35 else 0.0
            bass = bass * 0.15 + norm * 0.85 if norm > bass else bass * 0.72 + norm * 0.28
            kick = raw_kick if raw_kick > kick else kick * 0.65

            means = np.bincount(band, weights=fft[in_band], minlength=NUM_BARS) / per_band
            cur = np.minimum(1.0, means * boost / max(1.2, peak * 0.85))
            bars = np.maximum(cur, bars * 0.68)

            STATE["bass"], STATE["kick"] = round(bass, 3), round(kick, 3)
            STATE["spectrum"] = [round(float(x), 2) for x in bars]


def monitor_audio():
    warnings.filterwarnings("ignore", module="soundcard")
    warned = False
    while STATE["running"]:
        try:
            if sys.platform == "win32":
                import ctypes
                ctypes.windll.ole32.CoInitialize(None)
            import soundcard as sc
            mic = _find_loopback(sc)
            if mic is not None:
                _capture(sc, mic)
            elif not warned:
                warned = True
                log.info("Немає loopback-пристрою: візуалізатор вимкнено (на macOS встановіть BlackHole)")
        except Exception as e:
            if not warned:
                warned = True
                log.warning("Захоплення звуку недоступне: %s", e)
        _silence()
        time.sleep(3)
