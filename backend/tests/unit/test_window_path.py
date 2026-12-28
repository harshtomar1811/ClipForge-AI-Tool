"""The way of the vertical window. Only numbers, no pictures."""

import itertools

import numpy as np
import pytest

from clipforge.engines.vision.path import (
    HALF,
    VERTICAL,
    fits_together,
    follow,
    holds_face,
    stay_at,
    window_size,
)
from clipforge.engines.vision.tracks import Track, Values
from clipforge.engines.vision.types import Point, Window

RATE = 25
WIDE = 16 / 9


def _boxes(middle: Values, *, size: float = 0.25, y: float = 0.3) -> Values:
    """A face with this height whose middle goes this way from left to right."""
    width = size * 0.75 / WIDE
    rows = np.empty((len(middle), 5))
    rows[:, 0] = middle - width / 2
    rows[:, 1] = y
    rows[:, 2] = width
    rows[:, 3] = size
    rows[:, 4] = y + 0.4 * size
    return rows


def _follow(boxes: Values, *, lines: int = 1080, aspect: float = WIDE) -> Window:
    return follow(boxes, lines=lines, aspect=aspect, rate=RATE, start_ms=5_000)


def _times(boxes: Values) -> Values:
    times: Values = 5_000 + np.arange(len(boxes)) * 1000 / RATE
    return times


@pytest.mark.parametrize(
    ("aspect", "expected"),
    [(16 / 9, (0.3164, 1)), (9 / 16, (1, 1)), (1, (0.5625, 1)), (0.5, (1, 0.8889))],
)
def test_the_window_is_always_vertical(aspect: float, expected: tuple[float, float]) -> None:
    width, height = window_size(VERTICAL, aspect)
    assert (width, height) == pytest.approx(expected, abs=0.0001)
    assert width * aspect / height == pytest.approx(9 / 16)


def test_small_movements_do_not_move_the_window() -> None:
    time = np.arange(20 * RATE) / RATE
    nodding = 0.5 + 0.02 * np.sin(2 * time) + 0.005 * np.sin(11 * time)
    window = _follow(_boxes(nodding))
    assert len(window.points) == 1
    assert window.at(9_000)[0] + window.width / 2 == pytest.approx(0.5, abs=0.02)


def test_the_window_follows_softly() -> None:
    """Somebody changes the chair: from the left to the right within one second."""
    walk = np.concatenate([np.full(75, 0.3), np.linspace(0.3, 0.7, 25), np.full(75, 0.7)])
    boxes = _boxes(walk)
    window = _follow(boxes)
    x = np.array([window.at(time)[0] for time in _times(boxes)])
    assert x[0] + window.width / 2 == pytest.approx(0.3, abs=0.04)
    assert x[-1] + window.width / 2 == pytest.approx(0.7, abs=0.04)
    steps = np.diff(x)
    # Never back, never a jump, and quiet before and after.
    assert steps.min() >= -0.0005
    assert steps.max() < 0.035
    assert np.abs(steps[:40]).max() < 0.0005 and np.abs(steps[-40:]).max() < 0.0005
    assert holds_face(window, _times(boxes), boxes).all()


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("size", [0.08, 0.25, 0.45])
def test_the_whole_face_always_stays_inside(seed: int, size: float) -> None:
    """Twelve people who wander around without a plan."""
    random = np.random.default_rng(seed)
    steps = np.convolve(random.normal(0, 0.012, 1_000), np.ones(15) / 15, mode="same")
    middle = np.clip(0.5 + np.cumsum(steps), size / 3, 1 - size / 3)
    boxes = _boxes(middle, size=size)
    window = _follow(boxes)
    assert holds_face(window, _times(boxes), boxes).mean() >= 0.98
    for point in window.points:
        assert -1e-6 <= point.x <= 1 - window.width + 1e-5
        assert -1e-6 <= point.y <= 1 - window.height + 1e-5
    # Few points, so that FFmpeg can follow them later.
    assert len(window.points) < len(boxes) / 4


def test_a_small_face_comes_closer_and_a_large_one_does_not() -> None:
    still = np.full(100, 0.5)
    assert _follow(_boxes(still, size=0.25)).height == 1
    closer = _follow(_boxes(still, size=0.08))
    assert closer.height == pytest.approx(800 / 1080, abs=0.001)
    # The eyes are a third of the way down.
    eyes = 0.3 + 0.4 * 0.08
    assert (eyes - closer.at(0)[1]) / closer.height == pytest.approx(0.36, abs=0.05)
    # A 4K video has more to give, and a small video nothing.
    assert _follow(_boxes(still, size=0.08), lines=2160).height == pytest.approx(0.5)
    assert _follow(_boxes(still, size=0.08), lines=720).height == 1


def test_both_halves_of_a_split_screen_stay_apart() -> None:
    left = _boxes(np.full(50, 0.3), size=0.2)
    window = follow(left, lines=1080, aspect=WIDE, rate=RATE, start_ms=0, is_half=True, room=0.4)
    assert window.width * WIDE / window.height == pytest.approx(HALF, abs=0.001)
    assert window.width <= 0.4


def test_two_people_who_sit_close_fit_into_one_window() -> None:
    def track(x: float) -> Track:
        return Track(0, 0, _boxes(np.full(10, x), size=0.2), 1.0)

    assert fits_together([track(0.45), track(0.6)], WIDE)
    assert not fits_together([track(0.3), track(0.7)], WIDE)


def test_a_window_between_two_points() -> None:
    points = [Point(time_ms=1_000, x=0.0, y=0.2), Point(time_ms=2_000, x=0.4, y=0.0)]
    window = Window(width=0.3, height=1, points=points)
    assert window.at(0) == (0.0, 0.2)
    assert window.at(1_250) == pytest.approx((0.1, 0.15))
    assert window.at(9_000) == (0.4, 0.0)


@pytest.mark.parametrize(("x", "y"), itertools.product((0.0, 0.5, 1.0), repeat=2))
def test_a_fixed_window_never_leaves_the_picture(x: float, y: float) -> None:
    window = stay_at(x, y, WIDE, 0)
    left, top = window.at(0)
    assert 0 <= left <= 1 - window.width + 1e-5
    assert 0 <= top <= 1 - window.height + 1e-5
