"""The measuring tools must be right, or every reported number is wrong."""

import pytest

from clipforge.engines.speech.types import Turn, Word
from clipforge.tools.measure import compare_words, speaker_error_rate


def _words(*items: tuple[str, int]) -> list[Word]:
    return [Word(text=t, start_ms=start, end_ms=start + 100, confidence=1) for t, start in items]


def _turns(*items: tuple[int, int, int]) -> list[Turn]:
    return [Turn(speaker=speaker, start_ms=start, end_ms=end) for speaker, start, end in items]


def test_word_errors_and_word_times() -> None:
    truth = _words(("Good", 0), ("morning", 500), ("dear", 1000), ("listeners", 1500))
    found = _words(("good", 40), ("morning,", 650), ("listeners", 1520))
    errors, times = compare_words(truth, found)
    assert (errors.words, errors.errors) == (4, 1)
    # "Good" is 40 ms late, "morning" 150 ms and "listeners" 20 ms.
    assert (times.compared, times.close, times.typical_offset_ms) == (3, 2, 40)
    assert times.largest_offset_ms == 150
    assert times.share_close == pytest.approx(2 / 3)


def test_nothing_recognised_is_everything_wrong() -> None:
    errors, times = compare_words(_words(("Hello", 0)), [])
    assert (errors.rate, times.share_close) == (1.0, 0.0)


TRUTH = _turns((0, 0, 10_000), (1, 10_000, 20_000))


@pytest.mark.parametrize(
    ("found", "rate"),
    [
        # The numbers of the voices are swapped, which is no mistake.
        (_turns((1, 0, 10_000), (0, 10_000, 20_000)), 0.0),
        # A change 0.2 seconds late is within the tolerance.
        (_turns((0, 0, 10_200), (1, 10_200, 20_000)), 0.0),
        # One voice for both people.
        (_turns((0, 0, 20_000)), 0.5),
        # Three voices for two people: the third one is wrong for 5 of 20 seconds.
        (_turns((0, 0, 10_000), (1, 10_000, 15_000), (2, 15_000, 20_000)), 0.25),
        # Nothing found at all.
        ([], 1.0),
        # Speech was invented for 10 more seconds.
        (_turns((0, 0, 10_000), (1, 10_000, 30_000)), 0.5),
    ],
)
def test_speaker_errors(found: list[Turn], rate: float) -> None:
    assert speaker_error_rate(TRUTH, found) == pytest.approx(rate, abs=0.02)
