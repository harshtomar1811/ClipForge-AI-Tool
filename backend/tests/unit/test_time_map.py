"""The one place that turns original times into times of the finished clip."""

import random
from fractions import Fraction

import pytest

from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.speech.types import Span

RATES = [Fraction(24_000, 1001), Fraction(25), Fraction(30_000, 1001), Fraction(30), Fraction(60)]


def _span(start: int, end: int) -> Span:
    return Span(start_ms=start, end_ms=end)


def test_the_example_from_the_manual() -> None:
    """A clip from 754.20 to 801.60 s, without the silence from 765.00 to 766.40 s."""
    time = TimeMap(_span(754_200, 801_600), [_span(765_000, 766_400)], Fraction(25))
    assert time.to_output(754_200) == 0
    assert time.to_output(760_000) == 5_800
    assert time.to_output(770_000) == 14_400
    assert time.to_output(801_600) == 46_000 == time.length_ms
    assert time.to_output(765_500) is None
    assert time.near(765_500) == 10_800
    assert time.to_original(14_400) == 770_000


@pytest.mark.parametrize("rate", RATES)
def test_there_and_back_with_many_cuts(rate: Fraction) -> None:
    chance = random.Random(4)  # noqa: S311 - only test data
    removed, end = [], 1_000
    while end < 170_000:
        start = end + chance.randint(150, 9_000)
        end = start + chance.randint(1, 2_500)
        removed.append(_span(start, end))
    time = TimeMap(_span(777, 180_003), removed, rate)

    # The pieces follow each other without a gap in the finished clip.
    places = [piece.place for piece in time.pieces]
    assert places == [sum(p.count for p in time.pieces[:i]) for i in range(len(places))]
    assert time.pictures == sum(piece.count for piece in time.pieces)
    for _ in range(300):
        moment = chance.uniform(777, 180_003)
        output = time.to_output(moment)
        if output is not None and output < time.length_ms:
            assert time.to_original(output) == pytest.approx(moment, abs=1e-6)
    # A cut is never longer than what was asked for.
    asked = sum(cut.length_ms for cut in removed)
    assert 180_003 - 777 - time.length_ms <= asked + 2 * 1000 / rate


def test_cuts_that_touch_or_overlap_count_once() -> None:
    cuts = [_span(1_000, 2_000), _span(1_500, 3_000), _span(3_000, 3_400)]
    time = TimeMap(_span(0, 5_000), cuts, Fraction(25))
    assert [(p.first, p.count) for p in time.pieces] == [(0, 25), (85, 40)]


def test_a_flash_between_two_cuts_disappears() -> None:
    cuts = [_span(1_000, 2_000), _span(2_050, 3_000)]
    time = TimeMap(_span(0, 5_000), cuts, Fraction(25))
    assert [(p.first, p.count) for p in time.pieces] == [(0, 25), (75, 50)]


def test_a_cut_shorter_than_a_picture_does_nothing() -> None:
    assert TimeMap(_span(0, 1_000), [_span(501, 530)], Fraction(25)).pictures == 25


def test_a_clip_is_never_empty() -> None:
    time = TimeMap(_span(0, 1_000), [_span(0, 1_000)], Fraction(25))
    assert time.pictures == 25


def test_cuts_at_both_ends() -> None:
    cuts = [_span(0, 400), _span(4_800, 6_000)]
    time = TimeMap(_span(0, 5_000), cuts, Fraction(25))
    assert (time.length_ms, time.to_output(400), time.near(0)) == (4_400, 0, 0)
