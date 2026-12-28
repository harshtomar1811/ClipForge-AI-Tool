"""Finds every possible clip, measures it, and keeps the best for the model.

An hour of speech has thousands of possible clips. Reading one takes the language
model several seconds, so cheap measurements choose about 40 per hour first.
"""

import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from clipforge.engines.highlights.score import (
    MOST_OVERLAP,
    Weights,
    overlap_share,
    total_score,
)
from clipforge.engines.highlights.topics import Vectors
from clipforge.engines.highlights.types import (
    Criterion,
    Headline,
    Rating,
    Sentence,
    Story,
    Wish,
)
from clipforge.engines.highlights.words import (
    ANSWERING,
    ASKING,
    COMMON,
    DANGLING,
    POINTING,
    STRONG,
    count_phrases,
    find_numbers,
    starts_with,
)
from clipforge.engines.speech.assemble import SOUND_FILLERS
from clipforge.engines.speech.text import normalise
from clipforge.engines.speech.voice import SAMPLES_PER_MS, Sound

# A little air around the words, if there is a pause.
BEFORE_MS, AFTER_MS = 150, 300

PER_HOUR = 40
FEWEST = 16
# Above this, two versions of the same moment are too similar to compare.
SAME_VERSION = 0.6

# Above this, two clips use nearly the same words.
SAME_WORDS = 0.75

_LOUDNESS_STEP_MS = 100


@dataclass(slots=True)
class Possible:
    """A clip that fits your limits, from sentence `first` to sentence `last`."""

    first: int
    last: int
    start_ms: int
    end_ms: int
    measured: dict[Criterion, float]
    # Filled in by the language model.
    ratings: dict[Criterion, Rating] = field(default_factory=dict)
    reason: str = ""
    headlines: list[Headline] = field(default_factory=list)
    twins: list[int] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Facts:
    """What the measurements need to know about one sentence."""

    words: list[str]
    content: frozenset[str]
    numbers: int
    is_question: bool
    is_dangling: bool
    is_pointing: bool
    is_answering: bool
    strong: int
    starts_with_filler: bool


def edges(sentences: Sequence[Sentence], first: int, last: int) -> tuple[int, int]:
    """Start and end of a clip. Both lie between two words, never inside one."""
    begin, end = sentences[first], sentences[last]
    return (
        max(begin.start_ms - BEFORE_MS, (begin.before_ms + begin.start_ms + 1) // 2),
        min(end.end_ms + AFTER_MS, (end.end_ms + end.after_ms) // 2),
    )


def find_possible(
    story: Story,
    wish: Wish,
    weights: Weights,
    *,
    topics: Sequence[int],
    sound: Sound | None,
    closeness: Vectors | None,
) -> list[Possible]:
    """Every clip within your limits, with its measured signals.

    `closeness` says for every sentence how near it is to the topic you asked for.
    """
    sentences = story.sentences
    found = [
        Possible(first, last, *edges(sentences, first, last), measured={})
        for first in range(len(sentences))
        # A clip begins where a sentence begins, not after a comma.
        if first == 0 or sentences[first - 1].is_end
        for last in _endings(sentences, first, wish)
    ]
    if found:
        _measure(found, story, topics, sound, closeness)
    return found


def _endings(sentences: Sequence[Sentence], first: int, wish: Wish) -> list[int]:
    endings = []
    for last in range(first, len(sentences)):
        start, end = edges(sentences, first, last)
        if end - start > wish.max_ms:
            break
        if end - start >= wish.min_ms and sentences[last].is_end:
            endings.append(last)
    return endings


def _measure(
    found: list[Possible],
    story: Story,
    topics: Sequence[int],
    sound: Sound | None,
    closeness: Vectors | None,
) -> None:
    sentences = story.sentences
    facts = [_look_at(sentence) for sentence in sentences]
    loudness = _loudness(sound)
    variety = [
        len(frozenset().union(*(f.content for f in facts[clip.first : clip.last + 1])))
        / max(1, clip.end_ms - clip.start_ms)
        for clip in found
    ]
    usual_variety = statistics.median(variety) or 1.0
    swings = _place_in_order([_swing(loudness, clip.start_ms, clip.end_ms) for clip in found])
    near = (
        None
        if closeness is None
        else _stretch([_best_three(closeness[clip.first : clip.last + 1]) for clip in found])
    )
    starts = set(topics)
    ends = {topic - 1 for topic in topics} | {len(sentences) - 1}

    for index, clip in enumerate(found):
        opening, inside = facts[clip.first], facts[clip.first : clip.last + 1]
        final = sentences[clip.last]
        numbers = sum(fact.numbers for fact in inside)
        crossed = sum(clip.first + 1 < topic < clip.last for topic in topics)
        pause = min(1.0, (final.after_ms - final.end_ms) / 700)
        confidence = statistics.fmean(s.confidence for s in sentences[clip.first : clip.last + 1])
        clip.measured = {
            Criterion.HOOK: _limit(_hook(facts, clip.first)),
            Criterion.COMPLETENESS: _limit(
                0.5
                + 0.25 * (clip.first in starts)
                + 0.25 * (clip.last in ends)
                - 0.25 * crossed
                - 0.3 * opening.is_dangling
            ),
            Criterion.INFORMATION: _limit(
                0.4 * min(1.0, numbers / 3) + 0.4 * min(1.5, variety[index] / usual_variety)
            ),
            Criterion.STANDALONE: _limit(
                1.0
                - 0.6 * opening.is_dangling
                - 0.35 * opening.is_pointing
                - 0.4 * opening.is_answering
            ),
            Criterion.EMOTION: _limit(
                0.7 * swings[index]
                + 0.3 * min(1.0, sum(fact.strong for fact in inside) / max(3, len(inside) / 2))
            ),
            Criterion.ENDING: _limit(
                0.35
                + 0.5 * pause
                + 0.15 * _has_full_stop(final)
                - 0.3 * facts[clip.last].is_question
            ),
            # Below 0.5 the speech model was guessing.
            Criterion.CLARITY: _limit((confidence - 0.5) * 2),
        }
        if near is not None:
            clip.measured[Criterion.RELEVANCE] = near[index]


def _look_at(sentence: Sentence) -> _Facts:
    words = [key for word in sentence.text.split() if (key := normalise(word))]
    spoken = [word for word in words if word not in SOUND_FILLERS]
    return _Facts(
        words=spoken,
        content=frozenset(w for w in spoken if w not in COMMON and len(w) > 2),
        numbers=len(find_numbers(sentence.text)),
        is_question="?" in sentence.text or starts_with(spoken, ASKING),
        is_dangling=starts_with(spoken, DANGLING),
        is_pointing=starts_with(spoken, POINTING),
        is_answering=starts_with(spoken, ANSWERING),
        strong=count_phrases(spoken, STRONG),
        starts_with_filler=bool(words) and words[0] in SOUND_FILLERS,
    )


def _hook(facts: Sequence[_Facts], first: int) -> float:
    fact = facts[first]
    return (
        0.3
        + 0.35 * fact.is_question
        + 0.15 * (fact.numbers > 0)
        + 0.2 * (fact.strong > 0)
        + 0.1 * (4 <= len(fact.words) <= 16)
        - 0.3 * fact.is_dangling
        - 0.15 * fact.is_pointing
        - 0.2 * fact.is_answering
        - 0.15 * fact.starts_with_filler
        - 0.2 * (len(fact.words) < 3)
    )


def _has_full_stop(sentence: Sentence) -> bool:
    return sentence.text.rstrip("\"')]”’")[-1:] in tuple(".!?…।॥")  # noqa: RUF001


def _limit(value: float) -> float:
    return round(min(1.0, max(0.0, value)), 4)


def _loudness(sound: Sound | None) -> Vectors | None:
    """The loudness of every tenth of a second, in decibels."""
    if sound is None:
        return None
    step = _LOUDNESS_STEP_MS * SAMPLES_PER_MS
    pieces = sound[: len(sound) // step * step].reshape(-1, step)
    levels: Vectors = 20 * np.log10(np.sqrt((pieces**2).mean(1)) + 1e-4)
    return levels


def _swing(loudness: Vectors | None, start_ms: int, end_ms: int) -> float:
    """How much louder the loud moments are than the normal ones."""
    if loudness is None:
        return 0.0
    levels = loudness[start_ms // _LOUDNESS_STEP_MS : end_ms // _LOUDNESS_STEP_MS]
    spoken = levels[levels > -45]  # Silence is not calm speech.
    if len(spoken) < 10:
        return 0.0
    middle, loud = np.percentile(spoken, [50, 95])
    return float(loud - middle)


def _place_in_order(values: Sequence[float]) -> list[float]:
    """0 for the lowest value of this video, 1 for the highest."""
    if max(values) - min(values) < 1e-6:
        return [0.5] * len(values)
    order = np.argsort(np.argsort(np.array(values), kind="stable"), kind="stable")
    return [round(float(place) / (len(values) - 1), 4) for place in order]


def _best_three(values: Vectors) -> float:
    return float(np.sort(values)[-3:].mean())


def _stretch(values: Sequence[float]) -> list[float]:
    low, high = min(values), max(values)
    if high - low < 1e-6:
        return [0.5] * len(values)
    return [round((value - low) / (high - low), 4) for value in values]


_STRENGTHS = {
    Criterion.HOOK: (0.65, "a strong opening"),
    Criterion.COMPLETENESS: (0.75, "a complete topic"),
    Criterion.INFORMATION: (0.7, "specific details"),
    Criterion.EMOTION: (0.8, "a lively voice"),
    Criterion.ENDING: (0.8, "a clear pause at the end"),
}


def describe_signals(measured: dict[Criterion, float]) -> str:
    """One sentence about a clip, made only from the measurements."""
    strong = [text for c, (limit, text) in _STRENGTHS.items() if measured[c] >= limit]
    found = f"Measured: {', '.join(strong) if strong else 'nothing that stands out'}."
    if measured[Criterion.STANDALONE] < 0.7:
        found += " The beginning may refer to something said before."
    return found


def strongest_sentence(sentences: Sequence[Sentence]) -> str:
    """What the speaker said that would make the best headline."""
    facts = [_look_at(sentence) for sentence in sentences]
    # The first of several equally strong ones.
    best = max(range(len(facts)), key=lambda i: (len(facts[i].words) >= 4, _hook(facts, i), -i))
    return sentences[best].text


def make_short_list(
    found: Sequence[Possible], weights: Weights, *, duration_ms: int, wanted: int
) -> list[Possible]:
    """About 40 clips per hour, spread over the whole video."""
    size = max(FEWEST, 2 * wanted, round(PER_HOUR * duration_ms / 3_600_000))
    totals = {id(clip): total_score(clip.measured, weights) for clip in found}
    ranked = sorted(found, key=lambda clip: (-totals[id(clip)], clip.start_ms, clip.end_ms))

    chosen: list[Possible] = []

    def take(
        clips: Sequence[Possible], most: int, fits: Callable[[Possible, Possible], bool]
    ) -> None:
        for clip in clips:
            if most <= 0:
                return
            if all(clip is not other and fits(clip, other) for other in chosen):
                chosen.append(clip)
                most -= 1

    # First the best moment of every part of the video. Otherwise a lively beginning could
    # push out everything that comes later.
    moments = size * 2 // 3
    parts = max(1, moments // 2)
    for part in range(parts):
        begin, end = (duration_ms * n // parts for n in (part, part + 1))
        inside = [clip for clip in ranked if begin <= clip.start_ms < end]
        take(inside, 1, _is_another_moment)
    # Then the best other moments, wherever they are.
    take(ranked, moments - len(chosen), _is_another_moment)
    # Last, other versions of the best moments, so the model can choose the better one.
    take(ranked, size - len(chosen), _is_another_version)
    return sorted(chosen, key=lambda clip: (clip.start_ms, clip.end_ms))


def _is_another_moment(a: Possible, b: Possible) -> bool:
    return overlap_share(a, b) <= MOST_OVERLAP


def _is_another_version(a: Possible, b: Possible) -> bool:
    shared = max(0, min(a.end_ms, b.end_ms) - max(a.start_ms, b.start_ms))
    together = max(a.end_ms, b.end_ms) - min(a.start_ms, b.start_ms)
    return shared / together <= SAME_VERSION


def find_twins(texts: Sequence[str]) -> list[list[int]]:
    """For every clip, the others with nearly the same words.

    Many videos begin with a short preview of a later moment. Only one of the two
    should be suggested.
    """
    counts = [
        Counter(w for w in map(normalise, text.split()) if w and w not in COMMON) for text in texts
    ]
    lengths = [sum(n * n for n in count.values()) ** 0.5 or 1.0 for count in counts]
    return [
        [
            j
            for j, other in enumerate(counts)
            if i != j
            and sum(n * other[word] for word, n in count.items()) / (lengths[i] * lengths[j])
            >= SAME_WORDS
        ]
        for i, count in enumerate(counts)
    ]
