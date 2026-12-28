"""Topics, possible clips and the short list."""

import itertools

import numpy as np
import pytest

from clipforge.engines.highlights.candidates import (
    describe_signals,
    edges,
    find_possible,
    find_twins,
    make_short_list,
    strongest_sentence,
)
from clipforge.engines.highlights.score import Weights
from clipforge.engines.highlights.topics import describe_meaning, find_topics
from clipforge.engines.highlights.types import Criterion, Sentence, Story, Wish
from clipforge.engines.speech.types import Language
from clipforge.engines.speech.voice import SAMPLES_PER_MS
from clipforge.tools.sample_stories import load_sample


def _story(*texts: str, length: int = 5_000, gap: int = 400) -> Story:
    """Every sentence takes 5 seconds."""
    step = length + gap
    return Story(
        language=Language.ENGLISH,
        duration_ms=step * len(texts),
        sentences=[
            Sentence(
                text=text,
                speaker=0,
                confidence=0.9,
                is_end=not text.endswith(","),
                start_ms=index * step,
                end_ms=index * step + length,
                before_ms=max(0, index * step - gap),
                after_ms=(index + 1) * step,
            )
            for index, text in enumerate(texts)
        ],
    )


def _find(story: Story, wish: Wish, **changes: object) -> list[tuple[int, int]]:
    values = {"topics": [0], "sound": None, "closeness": None} | changes
    found = find_possible(story, wish, Weights(), **values)  # type: ignore[arg-type]
    return [(clip.first, clip.last) for clip in found]


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize(("shortest", "longest"), [(15, 90), (20, 45)])
def test_every_possible_clip_keeps_the_limits_and_cuts_no_word(
    language: Language, shortest: int, longest: int
) -> None:
    story = load_sample(language).story
    wish = Wish(min_ms=shortest * 1000, max_ms=longest * 1000)
    found = find_possible(story, wish, Weights(), topics=[0], sound=None, closeness=None)
    assert len(found) > 100
    for clip in found:
        assert wish.min_ms <= clip.end_ms - clip.start_ms <= wish.max_ms
        assert not any(
            s.start_ms < edge < s.end_ms
            for s in story.sentences
            for edge in (clip.start_ms, clip.end_ms)
        )
        assert story.sentences[clip.last].is_end
        assert all(0 <= value <= 1 for value in clip.measured.values())


def test_words_without_a_pause_share_one_edge() -> None:
    story = _story("One.", "Two.", "Three.", gap=0)
    assert edges(story.sentences, 1, 1) == (5_000, 10_000)
    story = _story("One.", "Two.", "Three.", gap=100)
    assert edges(story.sentences, 1, 1) == (5_050, 10_150)


def test_a_clip_never_begins_or_ends_after_a_comma() -> None:
    story = _story("First,", "then second.", "Third,", "then fourth.")
    assert _find(story, Wish(min_ms=5_000, max_ms=25_000)) == [(0, 1), (0, 3), (2, 3)]


def test_measurements_point_in_the_right_direction() -> None:
    story = _story(
        "Why do 9 of 10 restaurants close?",
        "They forget one simple number in the kitchen.",
        "And so that is why he did it.",
        "Yes.",
        gap=100,
    )
    found = find_possible(
        story, Wish(min_ms=5_000, max_ms=12_000), Weights(), topics=[0], sound=None, closeness=None
    )
    by_start = {clip.first: clip.measured for clip in found if clip.last == clip.first + 1}
    assert by_start[0][Criterion.HOOK] > 0.8 > 0.2 > by_start[2][Criterion.HOOK]
    assert by_start[0][Criterion.STANDALONE] == 1.0 > by_start[2][Criterion.STANDALONE]
    assert Criterion.RELEVANCE not in by_start[0]  # Nobody asked for a topic.
    assert "strong opening" in describe_signals(by_start[0])
    assert "said before" in describe_signals(by_start[2])
    assert strongest_sentence(story.sentences) == "Why do 9 of 10 restaurants close?"


def test_a_lively_voice_counts_as_emotion() -> None:
    story = _story(*["The same words again."] * 8)
    rng = np.random.default_rng(1)
    sound = rng.normal(0, 0.05, story.duration_ms * SAMPLES_PER_MS).astype(np.float32)
    loud = slice(27_000 * SAMPLES_PER_MS, 29_000 * SAMPLES_PER_MS)
    sound[loud] *= 8
    found = find_possible(
        story,
        Wish(min_ms=5_000, max_ms=11_000),
        Weights(),
        topics=[0],
        sound=sound,
        closeness=None,
    )
    liveliest = max(found, key=lambda clip: clip.measured[Criterion.EMOTION])
    assert liveliest.start_ms <= 27_000 and liveliest.end_ms >= 27_000


def test_a_wish_for_a_topic_is_measured() -> None:
    story = load_sample(Language.ENGLISH).story
    vectors = describe_meaning([s.text for s in story.sentences] + ["cakes on the menu"], None)
    found = find_possible(
        story, Wish(), Weights(), topics=[0], sound=None, closeness=vectors[:-1] @ vectors[-1]
    )
    best = max(found, key=lambda clip: clip.measured[Criterion.RELEVANCE])
    assert "cakes off the menu" in " ".join(
        s.text for s in story.sentences[best.first : best.last + 1]
    )


def test_a_new_topic_is_found() -> None:
    bread = [
        "We bake bread with flour.",
        "The bread needs flour and salt.",
        "Good flour, good bread.",
    ]
    cars = [
        "The car needs a new engine.",
        "An engine makes cars fast.",
        "Fast cars, big engine.",
    ]
    vectors = describe_meaning([*bread * 3, *cars * 3], None)
    assert find_topics(vectors) == [0, 9]
    assert find_topics(vectors[:5]) == [0]  # Too short for more than one topic.


def test_the_short_list_covers_the_whole_video() -> None:
    """The first ten minutes are full of questions, and the rest is calm."""
    texts = [f"Why did {n} people never tell the truth?" for n in range(100)]
    texts += [f"We walked along the river number {n}." for n in range(500)]
    story = _story(*texts)
    wish = Wish()
    found = find_possible(story, wish, Weights(), topics=[0], sound=None, closeness=None)
    chosen = make_short_list(found, Weights(), duration_ms=story.duration_ms, wanted=10)
    assert len(chosen) == round(40 * story.duration_ms / 3_600_000)
    # All of the lively moments together would fill the list more than twice.
    fifth = story.duration_ms // 5
    assert {clip.start_ms // fifth for clip in chosen} == set(range(5))
    # And it has two versions of some moment, to choose the better one.
    assert any(a.end_ms > b.start_ms + 5_000 for a, b in itertools.pairwise(chosen))


def test_a_repeated_moment_is_recognised() -> None:
    preview = "I lost everything on the best day of my business"
    later = "So yes, I lost everything on the best day of my business."
    assert find_twins([preview, "We sold bread at the market", later]) == [[2], [], [0]]
