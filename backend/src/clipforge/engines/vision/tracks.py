"""Follows each face through a shot, and recognises the same place in later shots.

Finding faces says where they are in one picture. A track says that the face in this
picture and the one in the next are the same. Nobody is identified: a person here is
only a number, and it is given by position, not by looks.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

from clipforge.engines.vision.faces import Face
from clipforge.engines.vision.frames import Picture

Values = npt.NDArray[np.float64]
Mask = npt.NDArray[np.bool_]

# A face may disappear this long, for example behind a hand.
LONGEST_GAP_SECONDS = 1.0
_SHORTEST_TRACK_SECONDS = 0.5
_SMALLEST_FACE = 0.03
_MOST_PEOPLE = 6

# How far a face may move between two looks, compared with its own size.
_REACH = 0.7
_LARGEST_GROWTH = 1.7

# Two shots from the same camera: the picture is nearly the same.
_SAME_VIEW = 14.0
_SAME_PLACE = 0.35


@dataclass(slots=True)
class Track:
    """One face from picture `first` on, without gaps."""

    shot: int
    first: int
    # One row for each picture: x, y, width, height, eyes. Parts of the picture.
    boxes: Values
    # How sure the detector was, on average.
    score: float
    person: int = -1
    # For each picture, from 0 to 1: does this face speak?
    talking: Values = field(default_factory=lambda: np.zeros(0))

    @property
    def last(self) -> int:
        return self.first + len(self.boxes) - 1

    @property
    def typical_box(self) -> Values:
        box: Values = np.median(self.boxes, axis=0)
        return box

    def covers(self, first: int, last: int) -> float:
        """Which part of these pictures shows the face."""
        shared = min(self.last, last) - max(self.first, first) + 1
        return max(0, shared) / max(1, last - first + 1)


@dataclass(slots=True)
class _Open:
    seen: list[tuple[int, Face]]

    @property
    def last(self) -> tuple[int, Face]:
        return self.seen[-1]


def follow_faces(
    looks: Sequence[tuple[int, Sequence[Face]]], *, shot: int, first: int, last: int, rate: float
) -> list[Track]:
    """Connect the faces of one shot.

    `looks` holds the number of each picture that was searched, and its faces. The
    pictures between two looks are filled in with a straight line.
    """
    finished: list[_Open] = []
    current: list[_Open] = []
    for number, faces in looks:
        still: list[_Open] = []
        for track in current:
            is_lost = (number - track.last[0]) / rate > LONGEST_GAP_SECONDS
            (finished if is_lost else still).append(track)
        current = still
        # The best fitting pairs first, and each face only once.
        pairs = sorted(
            (distance, i, j)
            for i, track in enumerate(current)
            for j, face in enumerate(faces)
            if (distance := _distance(track.last[1], face)) <= _REACH
        )
        used_tracks: set[int] = set()
        used_faces: set[int] = set()
        for _, i, j in pairs:
            if i not in used_tracks and j not in used_faces:
                current[i].seen.append((number, faces[j]))
                used_tracks.add(i)
                used_faces.add(j)
        current += [
            _Open([(number, face)])
            for j, face in enumerate(faces)
            if j not in used_faces and face.height >= _SMALLEST_FACE
        ]
    finished += current

    length = (last - first + 1) / rate
    shortest = min(_SHORTEST_TRACK_SECONDS, 0.5 * length)
    tracks = [
        _fill_in(track.seen, shot, first, last, rate)
        for track in finished
        if (track.last[0] - track.seen[0][0] + 1) / rate >= shortest
        and (len(track.seen) >= 3 or len(track.seen) == len(looks))
    ]
    # Large faces that stay long are the important ones. A crowd is not followed.
    tracks.sort(key=lambda t: -float(t.boxes[:, 3].sum()))
    return sorted(tracks[:_MOST_PEOPLE], key=lambda t: float(t.typical_box[0]))


def _distance(a: Face, b: Face) -> float:
    """How far apart two faces are, in face sizes. A very different size never fits."""
    growth = max(a.height / b.height, b.height / a.height)
    if growth > _LARGEST_GROWTH:
        return float("inf")
    across = (a.x + a.width / 2 - b.x - b.width / 2) / max(a.width, b.width)
    down = (a.y + a.height / 2 - b.y - b.height / 2) / max(a.height, b.height)
    return float(np.hypot(across, down))


def _fill_in(seen: list[tuple[int, Face]], shot: int, first: int, last: int, rate: float) -> Track:
    numbers = np.array([number for number, _ in seen])
    rows = np.array([(f.x, f.y, f.width, f.height, f.eyes) for _, f in seen])
    # One wrong box between two good ones disappears with a median of three.
    if len(rows) >= 3:
        middle = np.median(np.stack([rows[:-2], rows[1:-1], rows[2:]]), axis=0)
        rows = np.concatenate([rows[:1], middle, rows[-1:]])
    # A face that is found a moment after a cut was there from the beginning.
    reach = round(LONGEST_GAP_SECONDS / 2 * rate)
    begin = first if numbers[0] - first <= reach else int(numbers[0])
    end = last if last - numbers[-1] <= reach else int(numbers[-1])
    every = np.arange(begin, end + 1)
    boxes = np.stack([np.interp(every, numbers, rows[:, k]) for k in range(5)], axis=1)
    return Track(shot, begin, boxes, float(np.mean([face.score for _, face in seen])))


def number_people(tracks: Sequence[Track], views: Sequence[Picture]) -> int:
    """Give every track a person. Returns how many people there are.

    `views` holds one very small picture for each shot. An interview jumps back and forth
    between two cameras. If two shots show nearly the same picture and a face is in the
    same place, it is the same person.
    """
    groups: list[list[Track]] = []
    for track in sorted(tracks, key=lambda t: (t.shot, t.first)):
        fitting = [
            group
            for group in groups
            if any(_is_same_place(track, other, views) for other in group)
            and not any(_is_at_same_time(track, other) for other in group)
        ]
        if fitting:
            fitting[0].append(track)
        else:
            groups.append([track])
    for person, group in enumerate(groups):
        for track in group:
            track.person = person
    return len(groups)


def _is_at_same_time(a: Track, b: Track) -> bool:
    return a.first <= b.last and b.first <= a.last


def _is_same_place(a: Track, b: Track, views: Sequence[Picture]) -> bool:
    if a.shot != b.shot:
        difference = np.abs(views[a.shot].astype(np.int16) - views[b.shot]).mean()
        if difference > _SAME_VIEW:
            return False
    return overlap(a.typical_box, b.typical_box) >= _SAME_PLACE


def overlap(a: Values, b: Values) -> float:
    """The shared area of two boxes, compared with the area of both together."""
    across = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    down = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    shared = max(0.0, float(across)) * max(0.0, float(down))
    return shared / float(a[2] * a[3] + b[2] * b[3] - shared)


def runs(mask: Mask) -> list[tuple[int, int]]:
    """The first and last place of every run of True."""
    edges = np.flatnonzero(np.diff(np.concatenate([[False], mask, [False]]).astype(np.int8)))
    return [(int(a), int(b) - 1) for a, b in edges.reshape(-1, 2)]
