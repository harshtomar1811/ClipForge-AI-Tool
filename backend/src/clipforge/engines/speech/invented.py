"""Recognises text that a speech model made up.

Whisper always answers, also when it understood nothing. Two signs give invented
text away: the model repeats itself, or it is unsure and hears no speech.
"""

from collections.abc import Sequence
from typing import Protocol

from clipforge.engines.speech.text import normalise
from clipforge.engines.speech.types import Word

# Text that repeats itself can be packed very small. Normal speech packs to about
# half its size. These limits are the ones that OpenAI chose for Whisper.
HIGHEST_COMPRESSION = 2.4
LOWEST_LOG_PROBABILITY = -1.0
HIGHEST_NO_SPEECH = 0.6

# "no no no" is normal speech. The same words six times in a row are not.
MOST_REPEATS = 5
LONGEST_LOOP = 8


class Answer(Protocol):
    avg_logprob: float
    compression_ratio: float
    no_speech_prob: float


def is_doubtful(answer: Answer) -> bool:
    if answer.compression_ratio > HIGHEST_COMPRESSION:
        return True
    return answer.avg_logprob < LOWEST_LOG_PROBABILITY and answer.no_speech_prob > HIGHEST_NO_SPEECH


def remove_loops(words: Sequence[Word]) -> list[Word]:
    """Keep only the first of many repetitions, for example "thank you" 30 times."""
    keys = [normalise(word.text) for word in words]
    kept: list[Word] = []
    index = 0
    while index < len(words):
        length, repeats = _find_loop(keys, index)
        if repeats > MOST_REPEATS:
            kept += words[index : index + length]
            index += length * repeats
        else:
            kept.append(words[index])
            index += 1
    return kept


def _find_loop(keys: Sequence[str], start: int) -> tuple[int, int]:
    """The shortest group of words that repeats from here on, and how often."""
    for length in range(1, LONGEST_LOOP + 1):
        group = keys[start : start + length]
        repeats = 1
        while keys[start + repeats * length : start + (repeats + 1) * length] == group:
            repeats += 1
        if repeats > MOST_REPEATS:
            return length, repeats
    return 1, 1
