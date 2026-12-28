"""Cuts the sound at the same places as the picture, and makes it evenly loud.

This is done with plain numbers and not with FFmpeg filters. Every cut can then be placed
exactly, and the finished sound has exactly the length of the finished picture.
"""

import json
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np
import numpy.typing as npt

from clipforge.core.processes import run_command
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.media.convert import KEEP_SOUND_IN_STEP
from clipforge.engines.media.tools import SAFE_INPUT, Tools, ffmpeg

# One row for each moment, with the left and the right channel.
Sound = npt.NDArray[np.float32]

RATE = 48_000
RAW = ("-f", "f32le", "-ar", str(RATE), "-ac", "2")

# The two sides of a cut overlap this long. Without that, every cut would click.
JOIN_MS = 15
_FADE_IN_MS, _FADE_OUT_MS = 5, 40

# Louder than this, phones and apps distort. A little below 0, because the waves between
# two stored values can be higher than both.
_CEILING = 10 ** (-1.5 / 20)
_LIMITER_MS = 5
# More would make the noise of a very quiet recording unbearable.
_MOST_GAIN_DB = 20.0


@dataclass(frozen=True, slots=True)
class Loudness:
    before: float | None
    after: float | None
    gain_db: float


def read_sound(
    tools: Tools, source: Path, stream: int, start_ms: float, length_ms: float, folder: Path
) -> Sound:
    """The sound of a part of the video, with both channels and in full quality."""
    path = folder / "original.f32"
    ffmpeg(
        tools,
        [
            *(*SAFE_INPUT, "-ss", f"{start_ms / 1000:.6f}", "-t", f"{length_ms / 1000:.6f}"),
            *("-i", str(source), "-map", f"0:{stream}", "-af", KEEP_SOUND_IN_STEP),
            *(*RAW, str(path)),
        ],
    )
    sound = np.fromfile(path, "<f4").reshape(-1, 2)
    path.unlink()
    return sound


def cut_sound(sound: Sound, time: TimeMap, begins_ms: float) -> Sound:
    """Keep the pieces of the plan. `sound` begins at `begins_ms` of the original."""

    def sample(picture: int) -> int:
        return round(Fraction(picture * RATE) / time.rate)

    offset = round(begins_ms * RATE / 1000)
    total = sample(time.pictures)
    result = np.zeros((total, 2), np.float32)
    pieces = time.pieces
    half = JOIN_MS * RATE // 2000
    for index, piece in enumerate(pieces):
        place, end = sample(piece.place), sample(piece.place + piece.count)
        begin = sample(piece.first) - offset
        # Each piece reaches a little into the cut. There, both sides are mixed.
        before = min(half, place) if index else 0
        after = min(half, total - end) if index + 1 < len(pieces) else 0
        length = end - place + before + after
        part = _slice(sound, begin - before, length)
        volume = np.ones(length, np.float32)
        if before:
            volume[: 2 * before] = _rise(2 * before)[:length]
        if after:
            volume[-2 * after :] *= _rise(2 * after)[::-1][-length:]
        result[place - before : end + after] += part * volume[:, None]
    result[: _FADE_IN_MS * RATE // 1000] *= _rise(_FADE_IN_MS * RATE // 1000)[:total, None]
    fade = min(total, _FADE_OUT_MS * RATE // 1000)
    result[-fade:] *= _rise(fade)[::-1, None]
    return result


def _slice(sound: Sound, start: int, length: int) -> Sound:
    """Like sound[start : start + length], with silence where there is no sound."""
    part = np.zeros((length, 2), np.float32)
    a, b = max(0, start), min(len(sound), start + length)
    if b > a:
        part[a - start : b - start] = sound[a:b]
    return part


def _rise(count: int) -> npt.NDArray[np.float32]:
    """From silence to full volume. Two of them crossing keep the same power."""
    steps = (np.arange(count) + 0.5) / max(1, count)
    rise: npt.NDArray[np.float32] = np.sin(steps * np.pi / 2).astype(np.float32)
    return rise


def even_out(tools: Tools, sound: Sound, target: float, folder: Path) -> tuple[Sound, Loudness]:
    """Bring the whole clip to one loudness. The differences inside of it stay."""
    before = measure_loudness(tools, sound, folder)
    if before is None:
        return sound, Loudness(None, None, 0.0)
    gain = min(_MOST_GAIN_DB, target - before)
    louder = limit(sound * np.float32(10 ** (gain / 20)))
    return louder, Loudness(before, measure_loudness(tools, louder, folder), gain)


def measure_loudness(tools: Tools, sound: Sound, folder: Path) -> float | None:
    """How loud people hear it, in LUFS (the standard ITU-R BS.1770). None: silence."""
    path = folder / "measure.f32"
    sound.astype("<f4").tofile(path)
    result = run_command(
        tools.ffmpeg,
        [
            *("-hide_banner", "-nostdin", "-nostats", *RAW, "-i", str(path)),
            *("-af", "loudnorm=print_format=json", "-f", "null", "-"),
        ],
        timeout=300,
    )
    path.unlink()
    found = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", result.stderr)
    if result.exit_code != 0 or found is None:
        return None
    value = float(json.loads(found.group())["input_i"])
    return value if value > -70 else None


def limit(sound: Sound) -> Sound:
    """Turn the volume down for a moment around each peak that is too high.

    For every moment, the lowest volume that is needed nearby is taken, and then the
    average of the neighbourhood. So the volume goes down softly before the peak comes.
    """
    peaks = np.abs(sound).max(axis=1)
    if len(peaks) == 0 or peaks.max() <= _CEILING:
        return sound
    needed = np.minimum(1.0, _CEILING / np.maximum(peaks, 1e-9))
    reach = _LIMITER_MS * RATE // 1000
    lowest = _sliding_minimum(needed, reach)
    window = 2 * reach + 1
    added = np.cumsum(np.pad(lowest, (reach + 1, reach), mode="edge"))
    volume = (added[window:] - added[:-window]) / window
    return (sound * volume[: len(sound), None]).astype(np.float32)


def _sliding_minimum(values: npt.NDArray[np.float64], reach: int) -> npt.NDArray[np.float64]:
    """The smallest value within `reach` places on both sides (van Herk's method)."""
    window = 2 * reach + 1
    padded = np.pad(values, (reach, reach + window), constant_values=1.0)
    padded = padded[: len(padded) // window * window]
    blocks = padded.reshape(-1, window)
    forward = np.minimum.accumulate(blocks, axis=1).ravel()
    backward = np.minimum.accumulate(blocks[:, ::-1], axis=1)[:, ::-1].ravel()
    count = len(values)
    return np.minimum(backward[:count], forward[window - 1 : window - 1 + count])
