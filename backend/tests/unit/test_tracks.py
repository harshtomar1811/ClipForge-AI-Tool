"""Following faces through a shot."""

import numpy as np

from clipforge.engines.vision.faces import Face
from clipforge.engines.vision.framing import boxes_of
from clipforge.engines.vision.tracks import Track, follow_faces, number_people, runs

RATE = 25


def _face(x: float, *, size: float = 0.2, y: float = 0.3) -> Face:
    return Face(x=x, y=y, width=size * 0.42, height=size, eyes=y + 0.4 * size, score=0.9)


def _follow(looks: list[tuple[int, list[Face]]], last: int) -> list[Track]:
    return follow_faces(looks, shot=0, first=0, last=last, rate=RATE)


def test_two_people_keep_their_track_when_the_order_changes() -> None:
    looks = []
    for number in range(0, 251, 5):
        pair = [_face(0.2 + number / 2500), _face(0.7)]
        looks.append((number, pair if number % 10 else pair[::-1]))
    left, right = _follow(looks, 250)
    assert (left.first, left.last, right.first, right.last) == (0, 250, 0, 250)
    assert left.boxes[-1, 0] > 0.29 and abs(right.boxes[-1, 0] - 0.7) < 0.001


def test_short_gaps_are_filled_and_long_ones_are_not() -> None:
    def looks(gap: range) -> list[tuple[int, list[Face]]]:
        return [(n, [] if n in gap else [_face(0.4)]) for n in range(0, 251, 5)]

    assert len(_follow(looks(range(100, 120)), 250)) == 1
    before, after = _follow(looks(range(100, 160)), 250)
    assert (before.last, after.first) == (95, 160)


def test_single_mistakes_disappear() -> None:
    """A lamp that looks like a face for a moment, and one wrong box."""
    looks = [(n, [_face(0.4)]) for n in range(0, 251, 5)]
    looks[10] = (50, [_face(0.4), _face(0.9)])
    looks[20] = (100, [_face(0.45)])
    (track,) = _follow(looks, 250)
    assert np.ptp(track.boxes[:, 0]) < 0.001


def test_the_same_person_after_a_cut_to_another_camera_and_back() -> None:
    wide, close = np.full((18, 32, 3), 40, np.uint8), np.full((18, 32, 3), 160, np.uint8)

    def track(shot: int, x: float) -> Track:
        (found,) = follow_faces(
            [(n, [_face(x)]) for n in range(shot * 100, shot * 100 + 96, 5)],
            shot=shot,
            first=shot * 100,
            last=shot * 100 + 99,
            rate=RATE,
        )
        return found

    tracks = [track(0, 0.2), track(0, 0.7), track(1, 0.21), track(2, 0.2), track(2, 0.7)]
    assert number_people(tracks, [wide, close, wide]) == 3
    assert [t.person for t in tracks] == [0, 1, 2, 0, 1]


def test_the_box_around_several_people_waits_during_gaps() -> None:
    first = Track(0, 0, np.tile([0.2, 0.3, 0.1, 0.2, 0.4], (50, 1)), 1, 0)
    second = Track(0, 20, np.tile([0.5, 0.2, 0.1, 0.2, 0.3], (50, 1)), 1, 1)
    both = boxes_of([first, second], [0, 1], 0, 99)
    assert np.allclose(both[10], [0.2, 0.3, 0.1, 0.2, 0.4])
    assert np.allclose(both[30], [0.2, 0.2, 0.4, 0.3, 0.3])
    assert np.allclose(both[99], both[69])


def test_runs() -> None:
    assert runs(np.array([0, 1, 1, 0, 1], bool)) == [(1, 2), (4, 4)]
    assert runs(np.zeros(3, bool)) == []
