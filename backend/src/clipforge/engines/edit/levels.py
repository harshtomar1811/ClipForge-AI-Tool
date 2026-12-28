"""How loud the clip is at every moment. Shows where a cut can hide."""

import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

STEP_MS = 10
_QUIETEST = -90.0


@dataclass(frozen=True, slots=True)
class SoundLevels:
    start_ms: int
    # One value in decibels for every hundredth of a second.
    values: npt.NDArray[np.float64]

    def _slice(self, start_ms: float, end_ms: float) -> tuple[int, int]:
        first = int((start_ms - self.start_ms) // STEP_MS)
        last = int(-(-(end_ms - self.start_ms) // STEP_MS))
        first = min(max(0, first), len(self.values) - 1)
        return first, min(max(first + 1, last), len(self.values))

    def quietest(self, start_ms: float, end_ms: float) -> tuple[int, float]:
        """The time and the level of the quietest moment in this span."""
        first, last = self._slice(start_ms, end_ms)
        index = first + int(np.argmin(self.values[first:last]))
        moment = self.start_ms + index * STEP_MS + STEP_MS // 2
        return round(min(max(moment, start_ms), end_ms)), float(self.values[index])

    def loud_part(self, start_ms: float, end_ms: float) -> float:
        """The level that one tenth of this span reaches."""
        first, last = self._slice(start_ms, end_ms)
        return float(np.percentile(self.values[first:last], 90))

    def typical(self, spans: list[tuple[int, int]]) -> float:
        """The usual level during these spans, for example during all words."""
        pieces = [self.values[slice(*self._slice(a, b))] for a, b in spans if b > a]
        return float(np.median(np.concatenate(pieces))) if pieces else _QUIETEST


def read_levels(path: Path, start_ms: int, end_ms: int) -> SoundLevels:
    """Measure a part of the prepared sound: one channel, 16 bits."""
    with wave.open(str(path)) as file:
        rate = file.getframerate()
        file.setpos(min(file.getnframes(), start_ms * rate // 1000))
        data = file.readframes(max(0, end_ms - start_ms) * rate // 1000)
    return measure(np.frombuffer(data, "<i2") / 32768, rate, start_ms)


def measure(samples: npt.NDArray[np.float64], rate: int, start_ms: int = 0) -> SoundLevels:
    step = rate * STEP_MS // 1000
    count = max(1, len(samples) // step)
    pieces = np.resize(samples, count * step) if len(samples) < step else samples[: count * step]
    power = np.mean(pieces.reshape(count, step) ** 2, axis=1)
    # Three hundredths together. A single one can fall between two waves of a deep voice.
    power = np.convolve(np.pad(power, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    return SoundLevels(start_ms, 10 * np.log10(np.maximum(power, 10 ** (_QUIETEST / 10))))
