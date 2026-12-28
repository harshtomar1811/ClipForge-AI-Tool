"""Compares results with the truth: words, word times and speakers."""

import itertools
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from clipforge.engines.speech.text import WordErrors, align
from clipforge.engines.speech.types import Span, Turn, Word

# Two people never agree exactly when a turn begins. Up to a quarter of a second
# beside a change does not count, which is the usual rule for this measurement.
TOLERANCE_MS = 250
CLOSE_MS = 100
_STEP_MS = 10


@dataclass(frozen=True, slots=True)
class WordTimes:
    compared: int
    close: int
    # Above zero: the model is usually late.
    typical_offset_ms: float
    largest_offset_ms: int

    @property
    def share_close(self) -> float:
        return self.close / self.compared if self.compared else 0.0


def compare_words(truth: Sequence[Word], found: Sequence[Word]) -> tuple[WordErrors, WordTimes]:
    """Word errors, and how exactly the correct words are timed."""
    pairs = align([word.text for word in truth], [word.text for word in found])
    errors = WordErrors(len(truth), sum(not pair.is_same for pair in pairs))
    offsets = [
        found[pair.new].start_ms - truth[pair.old].start_ms
        for pair in pairs
        if pair.is_same and pair.new is not None and pair.old is not None
    ]
    times = WordTimes(
        compared=len(offsets),
        close=sum(abs(offset) <= CLOSE_MS for offset in offsets),
        typical_offset_ms=statistics.median(offsets) if offsets else 0.0,
        largest_offset_ms=max(offsets, key=abs, default=0),
    )
    return errors, times


def speaker_error_rate(truth: Sequence[Turn], found: Sequence[Turn]) -> float:
    """The share of speech time with a missing, invented or wrong speaker."""
    end = max((turn.end_ms for turn in (*truth, *found)), default=0)
    right, guess = _by_time(truth, end), _by_time(found, end)
    ignored = [False] * len(right)
    for turn in truth:
        for edge in (turn.start_ms, turn.end_ms):
            first = max(0, (edge - TOLERANCE_MS) // _STEP_MS)
            last = min(len(right), (edge + TOLERANCE_MS) // _STEP_MS)
            ignored[first:last] = [True] * (last - first)
    moments = [(r, g) for r, g, skip in zip(right, guess, ignored, strict=True) if not skip]
    total = sum(r is not None for r, _ in moments)
    if total == 0:
        return 0.0

    # The model's numbers mean nothing. Find the best match of its voices to ours.
    voices = sorted({r for r, _ in moments if r is not None})
    guesses = sorted({g for _, g in moments if g is not None})
    counts: dict[tuple[int, int], int] = {}
    for r, g in moments:
        if r is not None and g is not None:
            counts[r, g] = counts.get((r, g), 0) + 1
    # Padding with None allows for more or fewer voices than there really are.
    options = [*guesses, *([None] * len(voices))]
    matched = max(
        sum(counts.get((v, g), 0) for v, g in zip(voices, choice, strict=True) if g is not None)
        for choice in itertools.permutations(options, len(voices))
    )
    spoken = sum(r is not None or g is not None for r, g in moments)
    return (spoken - matched) / total


def _by_time(turns: Sequence[Turn], end_ms: int) -> list[int | None]:
    timeline: list[int | None] = [None] * (end_ms // _STEP_MS + 1)
    for turn in turns:
        first, last = turn.start_ms // _STEP_MS, turn.end_ms // _STEP_MS
        timeline[first:last] = [turn.speaker] * (last - first)
    return timeline


# A suggestion and a marked moment are the same if they share half of the shorter one.
SAME_MOMENT = 0.5


def _is_same(clip: Span, moment: Span) -> bool:
    shared = clip.overlap_ms(moment.start_ms, moment.end_ms)
    return shared >= SAME_MOMENT * min(clip.length_ms, moment.length_ms)


def count_matches(clips: Sequence[Span], moments: Sequence[Span]) -> int:
    """How many clips show one of the moments."""
    return sum(any(_is_same(clip, moment) for moment in moments) for clip in clips)


def count_found(moments: Sequence[Span], clips: Sequence[Span]) -> int:
    """How many of the moments appear in one of the clips."""
    return sum(any(_is_same(clip, moment) for clip in clips) for moment in moments)
