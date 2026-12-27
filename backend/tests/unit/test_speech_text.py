"""Comparing texts, times after a correction, and text that a model made up."""

import pytest

from clipforge.engines.speech.invented import is_doubtful, remove_loops
from clipforge.engines.speech.text import WordErrors, align, count_errors, normalise
from clipforge.engines.speech.types import Word
from clipforge.services.transcripts import place_words


def words(text: str, *, length: int = 100, gap: int = 0) -> list[Word]:
    """Every word takes the same time, one after the other."""
    return [
        Word(text=t, start_ms=i * (length + gap), end_ms=i * (length + gap) + length, confidence=1)
        for i, t in enumerate(text.split())
    ]


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("Hello,", "hello"),
        ("DON'T", "don’t"),  # noqa: RUF001 - a curly apostrophe
        ("हाँ", "हां।"),
        ("ज़रूर", "जरूर"),
    ],
)
def test_spelling_variants_count_as_the_same_word(one: str, two: str) -> None:
    assert normalise(one) == normalise(two) != ""


def test_hindi_vowel_signs_are_not_lost() -> None:
    assert normalise("की") != normalise("का")


@pytest.mark.parametrize(
    ("correct", "written", "errors"),
    [
        ("we make good clips", "We make good clips.", 0),
        ("we make good clips", "we bake good clips", 1),  # wrong
        ("we make good clips", "we make clips", 1),  # missing
        ("we make good clips", "we make very good clips", 1),  # extra
        ("मैं घर जा रहा हूँ", "मैं घर जा रही हूं", 1),
        ("yes", "", 1),
    ],
)
def test_word_errors(correct: str, written: str, errors: int) -> None:
    measured = count_errors(correct, written)
    assert (measured.words, measured.errors) == (len(correct.split()), errors)


def test_no_words_give_no_rate() -> None:
    assert WordErrors().rate is None
    assert (WordErrors(10, 1) + WordErrors(10, 3)).rate == 0.2


def test_alignment_covers_both_texts_in_order() -> None:
    pairs = align(["a", "b", "c", "d"], ["a", "x", "c", "d", "e"])
    assert [(p.old, p.new) for p in pairs] == [(0, 0), (1, 1), (2, 2), (3, 3), (None, 4)]
    assert [p.is_same for p in pairs] == [True, False, True, True, False]


def test_a_correction_keeps_the_times_of_unchanged_words() -> None:
    old = words("we bake good clips", gap=50)
    placed = place_words(old, ["We", "make", "really", "good", "clips"], 0, 550)
    times = {word.text: (word.start_ms, word.end_ms, source) for word, source in placed}
    assert times["We"] == (0, 100, 0)
    assert times["good"] == (300, 400, 2)
    # The two new words share the time between "we" and "good", by length.
    assert times["make"] == (100, 180, None)
    assert times["really"] == (180, 300, None)


@pytest.mark.parametrize("text", ["", "one", "all of this is completely new text here"])
def test_times_always_move_forward(text: str) -> None:
    placed = [word for word, _ in place_words(words("a b c"), text.split(), 0, 300)]
    assert [word.text for word in placed] == text.split()
    edges = [edge for word in placed for edge in (word.start_ms, word.end_ms)]
    assert edges == sorted(edges)
    assert all(0 <= edge <= 300 for edge in edges)


class Answer:
    def __init__(self, compression: float, probability: float, no_speech: float) -> None:
        self.compression_ratio = compression
        self.avg_logprob = probability
        self.no_speech_prob = no_speech


@pytest.mark.parametrize(
    ("answer", "doubtful"),
    [
        (Answer(1.6, -0.3, 0.1), False),
        (Answer(9.0, -0.1, 0.0), True),  # the same words again and again
        (Answer(1.0, -1.5, 0.9), True),  # unsure, and hears no speech
        (Answer(1.0, -1.5, 0.1), False),  # unsure, but somebody speaks
    ],
)
def test_doubtful_answers(answer: Answer, doubtful: bool) -> None:
    assert is_doubtful(answer) is doubtful


def test_loops_are_cut_and_normal_repetition_stays() -> None:
    looped = remove_loops(words("so " + "thank you " * 30 + "and bye"))
    assert " ".join(word.text for word in looped) == "so thank you and bye"
    normal = words("no no no that is very very good")
    assert remove_loops(normal) == normal
