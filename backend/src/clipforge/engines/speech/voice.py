"""Finds out where somebody speaks, before any words are recognised.

The small model for this comes with faster-whisper and runs on the processor. It
is needed for three things: Whisper invents text during long silences, word times
become more exact, and quiet "um"s without text can be found.
"""

import wave
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt

from clipforge.engines.errors import EngineError
from clipforge.engines.speech.types import Span

Sound = npt.NDArray[np.float32]

SAMPLE_RATE = 16_000
SAMPLES_PER_MS = SAMPLE_RATE // 1000

# Whisper listens to at most 30 seconds at once. This leaves room for the edges.
LONGEST_CLIP_MS = 28_000
# Shorter breaks stay inside a clip, so the model hears complete sentences.
LONGEST_BREAK_MS = 2_000
EDGE_MS = 200


def read_sound(path: Path) -> Sound:
    """Load `audio.wav` as numbers between -1 and 1. One hour needs 230 MB."""
    with wave.open(str(path), "rb") as file:
        shape = (file.getframerate(), file.getnchannels(), file.getsampwidth())
        if shape != (SAMPLE_RATE, 1, 2):
            raise EngineError("wrong_sound_format", f"{path.name} has an unexpected format.")
        data = file.readframes(file.getnframes())
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / np.float32(32768)


def length_ms(sound: Sound) -> int:
    return len(sound) // SAMPLES_PER_MS


def cut(sound: Sound, span: Span) -> Sound:
    return sound[span.start_ms * SAMPLES_PER_MS : span.end_ms * SAMPLES_PER_MS]


def find_speech(sound: Sound) -> list[Span]:
    """All pieces with speech. Breaks shorter than 0.3 seconds do not count."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    if len(sound) == 0:
        return []
    options = VadOptions(
        min_speech_duration_ms=100,
        min_silence_duration_ms=300,
        speech_pad_ms=30,
        # Someone who never pauses is cut at the quietest moment.
        max_speech_duration_s=(LONGEST_CLIP_MS - 2 * EDGE_MS) / 1000,
    )
    return [
        Span(start_ms=found["start"] // SAMPLES_PER_MS, end_ms=found["end"] // SAMPLES_PER_MS)
        for found in get_speech_timestamps(sound, options)
    ]


def make_clips(speech: Sequence[Span], total_ms: int) -> list[Span]:
    """Join neighbouring pieces of speech into clips for the speech model.

    A clip never cuts through speech. It gets a small edge on both sides, because
    quiet first sounds such as "f" or "h" are often missed by the voice detector.
    """
    groups: list[Span] = []
    for piece in speech:
        if groups:
            last = groups[-1]
            fits = piece.end_ms - last.start_ms <= LONGEST_CLIP_MS - 2 * EDGE_MS
            if fits and piece.start_ms - last.end_ms <= LONGEST_BREAK_MS:
                groups[-1] = Span(start_ms=last.start_ms, end_ms=piece.end_ms)
                continue
        groups.append(piece)

    clips = []
    for index, group in enumerate(groups):
        # Two edges must not overlap. A word in both clips would appear twice.
        before = group.start_ms - (groups[index - 1].end_ms if index else 0)
        after = (groups[index + 1].start_ms if index + 1 < len(groups) else total_ms) - group.end_ms
        clips.append(
            Span(
                start_ms=group.start_ms - min(EDGE_MS, max(0, before) // (2 if index else 1)),
                end_ms=group.end_ms + min(EDGE_MS, max(0, after) // 2),
            )
        )
    return clips
