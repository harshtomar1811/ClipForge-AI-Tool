"""Decides who is in the picture, like a director at a live show.

Two witnesses are heard. The transcript knows which voice speaks, but not which face it
belongs to. The speaking model knows which mouth moves with the sound, but it can be
wrong for a moment. Over the whole clip, both together give a dependable answer.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from clipforge.engines.vision.path import fits_together
from clipforge.engines.vision.tracks import Mask, Track, Values, runs
from clipforge.engines.vision.types import UNCERTAIN, Layout, Reason

# A new speaker gets the picture only if he keeps talking for about this long. A short
# "yes" from the other side does not count.
HOLD_SECONDS = 1.0

# Points for every picture go from 0 to 1. Changing the person costs this many seconds of
# a perfect lead. There and back costs it twice.
_SWITCH_SECONDS = 0.5

# The speaking model is rarely sure. So a face is compared with the face beside it that
# talks most, and not with a fixed value. This much is added to that value: when all
# mouths are nearly still, small differences mean nothing.
_NOISE = 0.15

# A voice belongs to a face that has at least this share while the voice is heard, and
# clearly more than every other face beside it.
_MATCH_LEAST = 0.35
_MATCH_LEAD = 0.20

# The transcript gives about one second in ten to the wrong voice. So a mouth that clearly
# moves with the sound counts a little more.
_TRUST_IN_MOUTHS = 0.6

# With a smaller lead than this, nobody can say who speaks. But whoever has less than the
# other value is certainly not the one.
_CLEAR_LEAD = 0.15
_SILENT_SHARE = 0.15

# A mouth that stays this still for the whole part does not belong to the voice, even if
# it did before. Perhaps somebody else sits on this chair now.
_STILL_SHARE = 0.10

# Both must talk at the same time for this long before the picture is split.
_BOTH_SECONDS = 1.5
_BOTH_TALK = 0.55

# This long without any face is a different picture, for example a slide.
_EMPTY_SECONDS = 3.0
# Below this height, a face is too small to see its lips. About 60 of 1080 pixels.
SMALL_FACE = 0.055

_SMOOTH_SECONDS = 0.6

# The picture changes this long before the next person begins, and not in the silence
# after the last one.
_AHEAD_SECONDS = 0.16


# For every picture, the place of a person in a list.
Ways = npt.NDArray[np.int_]


@dataclass(frozen=True, slots=True)
class Heard:
    """Pictures `first` to `last` during which one voice is heard."""

    first: int
    last: int
    speaker: int | None


@dataclass(frozen=True, slots=True)
class Scene:
    """One shot, in picture numbers."""

    first: int
    last: int
    is_screen: bool = False


@dataclass(slots=True)
class Choice:
    """What to show from picture `first` to picture `last`."""

    first: int
    last: int
    layout: Layout
    people: tuple[int, ...]
    reason: Reason
    confidence: float = 1.0

    @property
    def length(self) -> int:
        return self.last - self.first + 1


def match_voices(
    tracks: Sequence[Track], heard: Sequence[Heard], rate: float
) -> dict[int, set[int]]:
    """Which faces belong to which voice. A voice without a face is left out.

    A person who is filmed by two cameras has two numbers, so a voice can have several
    faces. Only faces that are visible at the same moment compete with each other.
    """
    matches: dict[int, set[int]] = {}
    shares = _shares(tracks, rate)
    for voice in {h.speaker for h in heard if h.speaker is not None}:
        spans = [(h.first, h.last) for h in heard if h.speaker == voice]
        talks: dict[int, Values] = {
            person: np.concatenate(
                [
                    _during(track, share, spans)
                    for track, share in zip(tracks, shares, strict=True)
                    if track.person == person
                ]
            )
            for person in {t.person for t in tracks}
        }
        average = {
            person: float(values.mean())
            for person, values in talks.items()
            if len(values) >= rate  # Less than a second proves nothing.
        }
        for person, share in average.items():
            rivals = [
                average.get(other, 0.0) for other in _seen_with(person, tracks) if other != person
            ]
            if share >= _MATCH_LEAST and share - max(rivals, default=0.0) >= _MATCH_LEAD:
                matches.setdefault(voice, set()).add(person)
    return matches


def _calm(track: Track, rate: float) -> Values:
    """The answers of the speaking model, without the short breaks between two words."""
    width = max(1, round(_SMOOTH_SECONDS * rate)) | 1
    padded = np.pad(track.talking, width // 2, mode="edge")
    calm: Values = np.convolve(padded, np.ones(width) / width, mode="valid")
    return calm


def _shares(tracks: Sequence[Track], rate: float) -> list[Values]:
    """How much each face talks, compared with the most talkative face in the picture."""
    if not tracks:
        return []
    most = np.zeros(max(t.last for t in tracks) + 1)
    calm = [_calm(track, rate) for track in tracks]
    for track, values in zip(tracks, calm, strict=True):
        span = slice(track.first, track.last + 1)
        most[span] = np.maximum(most[span], values)
    return [
        values / (most[track.first : track.last + 1] + _NOISE)
        for track, values in zip(tracks, calm, strict=True)
    ]


def _during(track: Track, values: Values, spans: Sequence[tuple[int, int]]) -> Values:
    pieces = [
        values[max(0, first - track.first) : max(0, last - track.first + 1)]
        for first, last in spans
    ]
    return np.concatenate([*pieces, np.zeros(0)])


def _seen_with(person: int, tracks: Sequence[Track]) -> set[int]:
    own = [t for t in tracks if t.person == person]
    return {
        other.person
        for other in tracks
        for track in own
        if other.first <= track.last and track.first <= other.last
    }


def direct(
    scene: Scene,
    tracks: Sequence[Track],
    heard: Sequence[Heard],
    matches: dict[int, set[int]],
    *,
    rate: float,
    aspect: float,
) -> list[Choice]:
    """The plan for one shot. `tracks` are the faces of this shot."""
    whole = Choice(scene.first, scene.last, Layout.FIT, (), Reason.NO_FACE)
    if scene.is_screen:
        whole.reason = Reason.SCREEN
        return [whole]
    if not tracks:
        return [whole]

    choices: list[Choice] = []
    for first, last, is_empty in _with_and_without_faces(scene, tracks, rate):
        if is_empty:
            choices.append(Choice(first, last, Layout.FIT, (), Reason.NO_FACE))
        else:
            choices += _choose_people(first, last, tracks, heard, matches, rate, aspect)
    return choices


def _with_and_without_faces(
    scene: Scene, tracks: Sequence[Track], rate: float
) -> list[tuple[int, int, bool]]:
    empty = np.ones(scene.last - scene.first + 1, bool)
    for track in tracks:
        empty[max(0, track.first - scene.first) : track.last - scene.first + 1] = False
    long_enough = np.zeros_like(empty)
    for first, last in runs(empty):
        # During a short break, the window simply waits where it is.
        long_enough[first : last + 1] = (last - first + 1) / rate >= _EMPTY_SECONDS
    pieces = [(a, b, True) for a, b in runs(long_enough)]
    pieces += [(a, b, False) for a, b in runs(~long_enough)]
    return [(a + scene.first, b + scene.first, is_empty) for a, b, is_empty in sorted(pieces)]


def _choose_people(
    first: int,
    last: int,
    tracks: Sequence[Track],
    heard: Sequence[Heard],
    matches: dict[int, set[int]],
    rate: float,
    aspect: float,
) -> list[Choice]:
    present = [t for t in tracks if t.first <= last and t.last >= first]
    people = sorted({t.person for t in present})
    if len(people) == 1:
        return [Choice(first, last, Layout.SINGLE, tuple(people), Reason.ONE_PERSON)]
    if fits_together(present, aspect):
        return [Choice(first, last, Layout.SINGLE, tuple(people), Reason.GROUP)]

    calm = [_calm(track, rate) for track in present]
    talking, visible = _as_table(first, last, present, calm, people)
    share, _ = _as_table(first, last, present, _shares(present, rate), people)
    points = _points(first, last, share, visible, people, heard, matches)
    speech = _speech_mask(first, last, heard)
    chosen = _cheapest_way(points, round(_SWITCH_SECONDS * rate))
    chosen = _wait_for_speech(chosen, speech, round(_AHEAD_SECONDS * rate))

    choices = []
    for index, person in enumerate(people):
        for a, b in runs(chosen == index):
            choices.append(Choice(first + a, first + b, Layout.SINGLE, (person,), Reason.SPEAKER))
    choices.sort(key=lambda c: c.first)
    choices = _split_when_both_talk(choices, talking, people, first, rate)
    choices = _drop_short(choices, round(HOLD_SECONDS * rate))
    for choice in choices:
        if choice.layout == Layout.SINGLE:
            _rate_choice(choice, first, points, share, speech, people, present)
    return _join(choices)


def _as_table(
    first: int, last: int, tracks: Sequence[Track], values: Sequence[Values], people: list[int]
) -> tuple[Values, Mask]:
    """One row for each person and one column for each picture, and who is visible."""
    table = np.zeros((len(people), last - first + 1))
    visible = np.zeros_like(table, bool)
    for track, own in zip(tracks, values, strict=True):
        row = people.index(track.person)
        a, b = max(first, track.first), min(last, track.last)
        table[row, a - first : b - first + 1] = own[a - track.first : b - track.first + 1]
        visible[row, a - first : b - first + 1] = True
    return table, visible


def _speech_mask(first: int, last: int, heard: Sequence[Heard]) -> Mask:
    mask = np.zeros(last - first + 1, bool)
    for h in heard:
        mask[max(0, h.first - first) : max(0, h.last - first + 1)] = True
    return mask


def _points(
    first: int,
    last: int,
    share: Values,
    visible: Mask,
    people: list[int],
    heard: Sequence[Heard],
    matches: dict[int, set[int]],
) -> Values:
    """Points for showing each person in each picture. In silence, nobody gets any."""
    points = np.zeros_like(share)
    for h in heard:
        a, b = max(first, h.first) - first, min(last, h.last) - first + 1
        if a >= b:
            continue
        own = matches.get(h.speaker, set()) if h.speaker is not None else set()
        known = [person in own for person in people]
        if any(known):
            voice = np.array(known, float)[:, None]
            points[:, a:b] = _TRUST_IN_MOUTHS * share[:, a:b] + (1 - _TRUST_IN_MOUTHS) * voice
        else:
            points[:, a:b] = share[:, a:b]
    return np.where(visible, points, points.min() - 0.5)


def _cheapest_way(points: Values, switch_price: int) -> Ways:
    """The best person for every picture, if each change costs something.

    This is the Viterbi algorithm. It goes through the pictures once and remembers, for
    every person, the best way to get there. Then it walks back from the best ending. A
    simple "whoever has most points now" would jump at every short word.
    """
    people, length = points.shape
    came_from = np.zeros((people, length), int)
    total = points[:, 0].copy()
    for time in range(1, length):
        best = int(np.argmax(total))
        # Stay, or come from whoever has the best total. Staying wins a tie.
        switching = total[best] - switch_price
        stays = total >= switching
        came_from[:, time] = np.where(stays, np.arange(people), best)
        total = np.where(stays, total, switching) + points[:, time]
    chosen = np.zeros(length, int)
    chosen[-1] = int(np.argmax(total))
    for time in range(length - 1, 0, -1):
        chosen[time - 1] = came_from[chosen[time], time]
    return chosen


def _wait_for_speech(chosen: Ways, speech: Mask, ahead: int) -> Ways:
    """Move each change to just before the new person speaks."""
    result = chosen.copy()
    begins = np.flatnonzero(speech)
    for change in np.flatnonzero(np.diff(chosen)) + 1:
        following = begins[begins >= change]
        if len(following):
            result[change : max(change, following[0] - ahead)] = chosen[change - 1]
    return result


def _split_when_both_talk(
    choices: list[Choice], talking: Values, people: list[int], first: int, rate: float
) -> list[Choice]:
    """Where two people talk at the same time, show both."""
    top = np.sort(talking, axis=0)
    second = top[-2] if len(top) > 1 else np.zeros(talking.shape[1])
    both = second >= _BOTH_TALK
    for a, b in runs(both):
        if (b - a + 1) / rate < _BOTH_SECONDS:
            continue
        average = talking[:, a : b + 1].mean(axis=1)
        pair = sorted(int(i) for i in np.argsort(-average)[:2])
        split = Choice(
            first + a,
            first + b,
            Layout.SPLIT,
            tuple(people[i] for i in pair),
            Reason.BOTH_TALK,
            round(float(average[pair].min()), 3),
        )
        choices = _insert(choices, split)
    return choices


def _insert(choices: list[Choice], new: Choice) -> list[Choice]:
    """Put a choice over the others. What lies below it is cut away."""
    result = []
    for old in choices:
        if old.first < new.first:
            result.append(_piece(old, old.first, min(old.last, new.first - 1)))
        if old.last > new.last:
            result.append(_piece(old, max(old.first, new.last + 1), old.last))
    result.append(new)
    return sorted((c for c in result if c.length > 0), key=lambda c: c.first)


def _piece(choice: Choice, first: int, last: int) -> Choice:
    return Choice(first, last, choice.layout, choice.people, choice.reason, choice.confidence)


def _drop_short(choices: list[Choice], shortest: int) -> list[Choice]:
    """Parts below one second go to their neighbour. The shortest ones go first."""
    choices = _join(choices)
    while len(choices) > 1:
        index = min(range(len(choices)), key=lambda i: choices[i].length)
        short = choices[index]
        if short.length >= shortest:
            break
        if index > 0:
            choices[index - 1].last = short.last
        else:
            choices[1].first = short.first
        del choices[index]
        choices = _join(choices)
    return choices


def _join(choices: list[Choice]) -> list[Choice]:
    joined: list[Choice] = []
    for choice in choices:
        before = joined[-1] if joined else None
        if before and (before.layout, before.people) == (choice.layout, choice.people):
            if choice.reason in UNCERTAIN:
                before.reason = choice.reason
            before.confidence = min(before.confidence, choice.confidence)
            before.last = choice.last
        else:
            joined.append(choice)
    return joined


def _rate_choice(
    choice: Choice,
    first: int,
    points: Values,
    share: Values,
    speech: Mask,
    people: list[int],
    tracks: Sequence[Track],
) -> None:
    """How clear was it? Without a clear answer, the safe layout is used and marked."""
    span = slice(choice.first - first, choice.last - first + 1)
    during = speech[span]
    if not during.any():
        choice.confidence = 1.0  # Nobody speaks, so nobody can be missed.
        return
    row = people.index(choice.people[0])
    own = points[row, span][during]
    others = np.delete(points[:, span][:, during], row, axis=0).max(axis=0)
    lead = float((own - others).mean())
    choice.confidence = round(min(1.0, max(0.0, lead)), 3)

    present = [t for t in tracks if t.first <= choice.last and t.last >= choice.first]
    talks = share[:, span][:, during].mean(axis=1)
    if lead >= _CLEAR_LEAD and talks[row] >= _STILL_SHARE:
        return
    choice.confidence = min(choice.confidence, _CLEAR_LEAD)
    is_small = max(float(t.typical_box[3]) for t in present) < SMALL_FACE
    choice.reason = Reason.SMALL_FACES if is_small else Reason.UNCLEAR
    here = {t.person for t in present}
    possible = tuple(
        person
        for person, value in zip(people, talks, strict=True)
        if value >= _SILENT_SHARE and person in here
    )
    if len(possible) < 2:
        possible = tuple(sorted(here))
    if len(possible) == 2:
        # Between two people, both can be shown. Then the right one is always there.
        choice.layout, choice.people = Layout.SPLIT, possible
    else:
        choice.layout, choice.people = Layout.CENTRE, ()
