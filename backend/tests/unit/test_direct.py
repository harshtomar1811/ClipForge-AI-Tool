"""Who is shown? Only numbers, so every situation can be tested."""

import itertools

import numpy as np
import pytest

from clipforge.engines.vision.direct import Choice, Heard, Scene, direct, match_voices
from clipforge.engines.vision.tracks import Track, Values
from clipforge.engines.vision.types import Layout, Reason

RATE = 25
WIDE = 16 / 9
SINGLE, SPLIT, FIT, CENTRE = Layout.SINGLE, Layout.SPLIT, Layout.FIT, Layout.CENTRE


def _face(person: int, x: float, talking: Values, *, size: float = 0.2, first: int = 0) -> Track:
    row = (x, 0.3, size * 0.75 / WIDE, size, 0.38)
    boxes = np.tile(np.array(row), (len(talking), 1))
    return Track(0, first, boxes, 0.9, person, talking)


def _talk(seconds: float, *turns: tuple[float, float], loud: float = 0.85) -> Values:
    values = np.full(round(seconds * RATE), 0.01)
    for start, end in turns:
        values[round(start * RATE) : round(end * RATE)] = loud
    return values


def _heard(*turns: tuple[int | None, float, float]) -> list[Heard]:
    return [Heard(round(a * RATE), round(b * RATE) - 1, who) for who, a, b in turns]


def _direct(
    tracks: list[Track], heard: list[Heard], seconds: float = 20, *, is_screen: bool = False
) -> list[Choice]:
    scene = Scene(0, round(seconds * RATE) - 1, is_screen)
    matches = match_voices(tracks, heard, RATE)
    plan = direct(scene, tracks, heard, matches, rate=RATE, aspect=WIDE)
    # Without holes, from the first to the last picture.
    assert (plan[0].first, plan[-1].last) == (scene.first, scene.last)
    assert all(b.first == a.last + 1 for a, b in itertools.pairwise(plan))
    return plan


def _summary(plan: list[Choice]) -> list[tuple[Layout, tuple[int, ...]]]:
    return [(choice.layout, choice.people) for choice in plan]


def test_two_people_take_turns() -> None:
    left = _face(0, 0.2, _talk(20, (1, 6), (12, 18)))
    right = _face(1, 0.7, _talk(20, (7, 11.5)))
    heard = _heard((5, 1, 6), (9, 7, 11.5), (5, 12, 18))
    assert match_voices([left, right], heard, RATE) == {5: {0}, 9: {1}}
    plan = _direct([left, right], heard)
    assert _summary(plan) == [(SINGLE, (0,)), (SINGLE, (1,)), (SINGLE, (0,))]
    # The change comes just before the new voice, not in the silence before it.
    assert plan[1].first / RATE == pytest.approx(7 - 0.16, abs=0.05)
    assert all(choice.reason == Reason.SPEAKER for choice in plan)


@pytest.mark.parametrize(("length", "changes"), [(0.4, False), (0.8, False), (1.6, True)])
def test_a_short_yes_does_not_change_the_picture(length: float, changes: bool) -> None:
    end = 8 + length
    left = _face(0, 0.2, _talk(20, (0, 7.8), (end + 0.2, 20)))
    right = _face(1, 0.7, _talk(20, (8, end)))
    heard = _heard((0, 0, 7.8), (1, 8, end), (0, end + 0.2, 20))
    assert len(_direct([left, right], heard)) == (3 if changes else 1)


def test_the_transcript_helps_when_the_mouth_is_hidden() -> None:
    """For three seconds a hand covers the speaker's mouth. His voice is known already."""
    left = _face(0, 0.2, _talk(20, (0, 5), (8, 10)))
    right = _face(1, 0.7, _talk(20, (10, 20)))
    heard = _heard((0, 0, 10), (1, 10, 20))
    assert _summary(_direct([left, right], heard)) == [(SINGLE, (0,)), (SINGLE, (1,))]


def test_the_mouth_helps_when_the_transcript_is_wrong() -> None:
    """The transcript gave four seconds of the right one to the left voice."""
    left = _face(0, 0.2, _talk(30, (0, 10)))
    right = _face(1, 0.7, _talk(30, (10, 30)))
    heard = _heard((0, 0, 14), (1, 14, 30))
    plan = _direct([left, right], heard, 30)
    assert _summary(plan) == [(SINGLE, (0,)), (SINGLE, (1,))]
    assert plan[1].first / RATE == pytest.approx(10, abs=0.5)


def test_without_names_the_mouths_decide() -> None:
    left = _face(0, 0.2, _talk(20, (0, 9)))
    right = _face(1, 0.7, _talk(20, (10, 20)))
    plan = _direct([left, right], _heard((None, 0, 20)))
    assert _summary(plan) == [(SINGLE, (0,)), (SINGLE, (1,))]


def test_both_talk_at_the_same_time() -> None:
    left = _face(0, 0.2, _talk(20, (0, 12)))
    right = _face(1, 0.7, _talk(20, (8, 20)))
    plan = _direct([left, right], _heard((0, 0, 12), (1, 12, 20)))
    assert _summary(plan) == [(SINGLE, (0,)), (SPLIT, (0, 1)), (SINGLE, (1,))]
    assert plan[1].reason == Reason.BOTH_TALK


def test_an_unclear_shot_is_marked_and_shows_both() -> None:
    """Somebody off screen speaks, and both visible people listen."""
    quiet = _talk(20)
    heard = _heard((0, 0, 20))
    pair = [_face(0, 0.2, quiet), _face(1, 0.7, quiet)]
    assert match_voices(pair, heard, RATE) == {}
    plan = _direct(pair, heard)
    assert _summary(plan) == [(SPLIT, (0, 1))]
    assert plan[0].reason == Reason.UNCLEAR

    # Three people do not fit into two halves.
    three = _direct([*pair, _face(2, 0.45, quiet)], heard)
    assert _summary(three) == [(CENTRE, ())]
    small = [_face(0, 0.2, quiet, size=0.04), _face(1, 0.7, quiet, size=0.04)]
    assert _direct(small, heard)[0].reason == Reason.SMALL_FACES


def test_somebody_else_on_the_same_chair() -> None:
    """The voice belonged to this face before, but now its mouth stays still."""
    first = [_face(0, 0.2, _talk(10, (0, 5))), _face(1, 0.7, _talk(10, (5, 10)))]
    later = [_face(0, 0.2, _talk(10), first=250), _face(1, 0.7, _talk(10), first=250)]
    heard = _heard((0, 0, 5), (1, 5, 10), (1, 12, 19))
    matches = match_voices([*first, *later], heard, RATE)
    assert matches == {0: {0}, 1: {1}}
    plan = direct(Scene(250, 499), later, heard, matches, rate=RATE, aspect=WIDE)
    assert (plan[0].layout, plan[0].reason) == (SPLIT, Reason.UNCLEAR)


def test_somebody_who_never_talks_does_not_count() -> None:
    mumble = np.full(500, 0.5)
    three = [_face(0, 0.1, mumble), _face(1, 0.45, _talk(20)), _face(2, 0.8, mumble)]
    plan = _direct(three, _heard((None, 0, 20)))
    assert _summary(plan) == [(SPLIT, (0, 2))]


def test_one_person_is_shown_whoever_speaks() -> None:
    listener = _face(3, 0.6, _talk(20))
    plan = _direct([listener], _heard((0, 0, 20)))
    assert _summary(plan) == [(SINGLE, (3,))]
    assert plan[0].reason == Reason.ONE_PERSON


def test_people_who_fit_together_stay_together() -> None:
    close = [_face(0, 0.42, _talk(20, (0, 9))), _face(1, 0.55, _talk(20, (10, 20)))]
    plan = _direct(close, _heard((0, 0, 9), (1, 10, 20)))
    assert _summary(plan) == [(SINGLE, (0, 1))]
    assert plan[0].reason == Reason.GROUP


def test_no_face_and_screens() -> None:
    assert _summary(_direct([], _heard((0, 0, 20)))) == [(FIT, ())]
    corner = _face(0, 0.85, _talk(20, (0, 20)))
    screen = _direct([corner], _heard((0, 0, 20)), is_screen=True)
    assert (screen[0].layout, screen[0].reason) == (FIT, Reason.SCREEN)
    # The presenter leaves after eight seconds. A short absence is waited out.
    leaves = _direct([_face(0, 0.4, _talk(8, (0, 8)))], _heard((0, 0, 20)))
    assert _summary(leaves) == [(SINGLE, (0,)), (FIT, ())]
    waits = _direct([_face(0, 0.4, _talk(18, (0, 18)))], _heard((0, 0, 20)))
    assert _summary(waits) == [(SINGLE, (0,))]


def test_one_person_and_two_cameras() -> None:
    """The same voice belongs to a face in the wide shot and to one in the close shot."""
    talk = _talk(10, (0, 10))
    wide_left, wide_right = _face(0, 0.2, talk), _face(1, 0.7, _talk(10))
    close = _face(2, 0.4, talk, size=0.4, first=250)
    close.shot = 1
    matches = match_voices([wide_left, wide_right, close], _heard((0, 0, 20)), RATE)
    assert matches == {0: {0, 2}}
