"""Plans the vertical frame for one clip, from the pictures to the finished parts.

    cuts -> faces -> tracks -> who speaks -> who is shown -> where the window is

Every step can be replaced alone. This file only connects them.
"""

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.voice import SAMPLES_PER_MS, Sound
from clipforge.engines.vision.direct import Choice, Heard, Scene, direct, match_voices
from clipforge.engines.vision.faces import Face, FaceFinder
from clipforge.engines.vision.frames import Film, Picture, read_pictures, shrink
from clipforge.engines.vision.path import follow, stay_in_middle
from clipforge.engines.vision.screens import looks_like_screen
from clipforge.engines.vision.talking import (
    PICTURES_PER_SECOND,
    SpeakingModel,
    cut_out_faces,
    describe_sound,
)
from clipforge.engines.vision.tracks import Track, Values, follow_faces, number_people
from clipforge.engines.vision.types import (
    FramingFile,
    Layout,
    Part,
    Reason,
    Shot,
    TrackData,
    Voice,
    Window,
)

RATE = PICTURES_PER_SECOND

# Faces move little in a fifth of a second. The pictures between are filled in.
_LOOK_EVERY = 5
_LOOK_SIZE = 960
_FILM_SIZE = 1280

# Directly beside a cut, a picture may still show the other side of it.
_BESIDE_CUT_MS = 40

OnProgress = Callable[[float, str], None]


@dataclass(slots=True)
class Seen:
    """What the pictures of a clip contain."""

    shots: list[Shot]
    scenes: list[Scene]
    tracks: list[Track]
    people: int


def picture_count(start_ms: int, end_ms: int) -> int:
    return max(1, math.ceil((end_ms - start_ms) * RATE / 1000))


def number_at(time_ms: float, start_ms: int) -> int:
    """The first picture at or after a time."""
    return math.ceil((time_ms - start_ms) * RATE / 1000 - 1e-9)


def find_people(
    tools: Tools,
    film: Film,
    finder: FaceFinder,
    cuts: Sequence[int],
    *,
    start_ms: int,
    end_ms: int,
    on_progress: Callable[[float], None],
) -> Seen:
    """Look for faces about five times a second, and follow them through each shot."""
    count = picture_count(start_ms, end_ms)
    borders = [start_ms, *sorted(c for c in cuts if start_ms < c < end_ms), end_ms]
    shots = [Shot(start_ms=a, end_ms=b) for a, b in itertools.pairwise(borders)]
    ranges = []
    for shot in shots:
        first = number_at(shot.start_ms, start_ms)
        last = min(count, number_at(shot.end_ms, start_ms)) - 1
        ranges.append((first, max(first, last)))

    wanted = {number for a, b in ranges for number in _looks(a, b)}
    looks: dict[int, list[Face]] = {}
    samples: dict[int, Picture] = {}
    middles = {number for a, b in ranges for number in _samples(a, b)}
    pictures = read_pictures(
        tools,
        film,
        size=film.fit(_LOOK_SIZE),
        rate=Fraction(RATE),
        start_ms=start_ms,
        end_ms=end_ms,
    )
    for number, picture in enumerate(pictures):
        if number in wanted:
            looks[number] = finder.find(picture)
        if number in middles:
            samples[number] = picture
        on_progress(min(1.0, number / count))

    tracks: list[Track] = []
    scenes: list[Scene] = []
    views: list[Picture] = []
    blank = np.zeros((18, 32, 3), np.uint8)
    for index, (first, last) in enumerate(ranges):
        found = follow_faces(
            [(n, looks[n]) for n in _looks(first, last) if n in looks],
            shot=index,
            first=first,
            last=last,
            rate=RATE,
        )
        seen = [samples[n] for n in _samples(first, last) if n in samples]
        is_screen = looks_like_screen(seen, found)
        shots[index] = shots[index].model_copy(update={"is_screen": is_screen})
        scenes.append(Scene(first, last, is_screen))
        views.append(shrink(seen[len(seen) // 2], 32, 18) if seen else blank)
        tracks += found
    return Seen(shots, scenes, tracks, number_people(tracks, views))


def _looks(first: int, last: int) -> list[int]:
    """The pictures of a shot that are searched for faces."""
    beside = math.ceil(_BESIDE_CUT_MS * RATE / 1000)
    a, b = first + beside, last - beside
    if a >= b:
        return [(first + last) // 2]
    return sorted({*range(a, b, _LOOK_EVERY), b})


def _samples(first: int, last: int) -> list[int]:
    return sorted({first + (last - first) * part // 4 for part in (1, 2, 3)})


def hear_people(
    tools: Tools,
    film: Film,
    model: SpeakingModel,
    seen: Seen,
    sound: Sound,
    *,
    start_ms: int,
    end_ms: int,
    on_progress: Callable[[float], None],
) -> None:
    """Fill in for every face, 25 times a second, how likely it is speaking."""
    count = picture_count(start_ms, end_ms)
    films = cut_out_faces(
        read_pictures(
            tools,
            film,
            size=film.fit(_FILM_SIZE),
            rate=Fraction(RATE),
            start_ms=start_ms,
            end_ms=end_ms,
        ),
        seen.tracks,
        lambda number: on_progress(0.6 * min(1.0, number / count)),
    )
    for index, (track, faces) in enumerate(zip(seen.tracks, films, strict=True)):
        begin = (start_ms + track.first * 1000 // RATE) * SAMPLES_PER_MS
        # A little more than needed: the last piece of sound reaches over the end.
        end = begin + (len(faces) + 1) * 1000 // RATE * SAMPLES_PER_MS
        table = describe_sound(sound[begin:end], len(faces))
        track.talking = model.judge(faces, table)
        on_progress(0.6 + 0.4 * (index + 1) / len(films))


def make_parts(
    seen: Seen,
    voices: Sequence[Voice],
    film: Film,
    lines: int,
    *,
    start_ms: int,
    end_ms: int,
) -> tuple[list[Part], dict[int, int]]:
    """Decide who is shown, and move the window. Needs no pictures any more."""
    heard = _as_pictures(voices, start_ms, end_ms)
    matches = match_voices(seen.tracks, heard, RATE)
    parts: list[Part] = []
    for index, (shot, scene) in enumerate(zip(seen.shots, seen.scenes, strict=True)):
        tracks = [t for t in seen.tracks if t.shot == index]
        plan = direct(scene, tracks, heard, matches, rate=RATE, aspect=film.aspect)
        for choice in plan:
            # A shot begins exactly at its cut, and not at the next picture of our grid.
            is_first, is_last = choice.first == scene.first, choice.last == scene.last
            begin = shot.start_ms if is_first else start_ms + choice.first * 1000 // RATE
            end = shot.end_ms if is_last else start_ms + (choice.last + 1) * 1000 // RATE
            parts.append(
                Part(
                    start_ms=begin,
                    end_ms=end,
                    layout=choice.layout,
                    people=list(choice.people),
                    windows=_windows(choice, tracks, film.aspect, lines, begin, start_ms),
                    reason=choice.reason,
                    confidence=choice.confidence,
                )
            )
    return parts, _best_faces(matches, seen.tracks)


def _as_pictures(voices: Sequence[Voice], start_ms: int, end_ms: int) -> list[Heard]:
    count = picture_count(start_ms, end_ms)
    heard = []
    for voice in voices:
        first = max(0, number_at(voice.start_ms, start_ms))
        last = min(count, number_at(voice.end_ms, start_ms)) - 1
        if last >= first:
            heard.append(Heard(first, last, voice.speaker))
    return heard


def _best_faces(matches: Mapping[int, set[int]], tracks: Sequence[Track]) -> dict[int, int]:
    """Each person belongs to one voice only: the one that fits a longer time."""
    length = {p: sum(len(t.boxes) for t in tracks if t.person == p) for p in {*_people(tracks)}}
    found: dict[int, int] = {}
    for voice, people in sorted(matches.items()):
        for person in sorted(people, key=lambda p: -length[p]):
            found.setdefault(person, voice)
    return found


def _people(tracks: Sequence[Track]) -> set[int]:
    return {t.person for t in tracks}


def _windows(
    choice: Choice, tracks: Sequence[Track], aspect: float, lines: int, begin: int, start_ms: int
) -> list[Window]:
    match choice.layout:
        case Layout.FIT:
            return []
        case Layout.CENTRE:
            return [stay_in_middle(aspect, begin)]
        case Layout.SINGLE:
            boxes = boxes_of(tracks, choice.people, choice.first, choice.last)
            face = _usual_face(tracks, choice.people)
            return [_follow(boxes, choice.first, aspect, lines, start_ms, face=face)]
        case Layout.SPLIT:
            each = [boxes_of(tracks, (p,), choice.first, choice.last) for p in choice.people]
            room = _room_between(*each)
            return [
                _follow(
                    boxes,
                    choice.first,
                    aspect,
                    lines,
                    start_ms,
                    is_half=True,
                    face=_usual_face(tracks, (person,)),
                    room=room,
                )
                for person, boxes in zip(choice.people, each, strict=True)
            ]


def _usual_face(tracks: Sequence[Track], people: Sequence[int]) -> float:
    """The height of the largest of these faces, over the whole shot."""
    return max(
        float(np.median(np.concatenate([t.boxes[:, 3] for t in tracks if t.person == person])))
        for person in people
    )


def plan_windows(
    made: FramingFile, layout: Layout, people: Sequence[int], start_ms: int, end_ms: int
) -> list[Window] | None:
    """The windows for a layout that somebody chose. None if a person is not visible."""
    count = picture_count(made.start_ms, made.end_ms)
    first = min(count - 1, max(0, number_at(start_ms, made.start_ms)))
    last = min(count, max(first + 1, number_at(end_ms, made.start_ms))) - 1
    tracks = [from_data(track) for track in made.tracks]
    visible = {t.person for t in tracks if t.first <= last and t.last >= first}
    if not set(people) <= visible:
        return None
    # Only the faces of this shot. The same person can sit elsewhere in another one.
    tracks = [t for t in tracks if t.first <= last and t.last >= first]
    choice = Choice(first, last, layout, tuple(people), Reason.MANUAL)
    aspect = made.width / made.height
    return _windows(choice, tracks, aspect, made.height, start_ms, made.start_ms)


def _follow(
    boxes: Values,
    first: int,
    aspect: float,
    lines: int,
    start_ms: int,
    *,
    face: float,
    is_half: bool = False,
    room: float = 1.0,
) -> Window:
    return follow(
        boxes,
        lines=lines,
        aspect=aspect,
        rate=RATE,
        start_ms=start_ms + first * 1000 // RATE,
        is_half=is_half,
        face=face,
        room=room,
    )


def _room_between(a: Values, b: Values) -> float:
    """How wide a window around one person may be before the other one is in it."""
    middles = [np.median(boxes[:, 0] + boxes[:, 2] / 2) for boxes in (a, b)]
    widths = [np.median(boxes[:, 2]) for boxes in (a, b)]
    return max(0.05, float(2 * abs(middles[0] - middles[1]) - max(widths)))


def boxes_of(tracks: Sequence[Track], people: Sequence[int], first: int, last: int) -> Values:
    """The box around these people for every picture. Where nobody is seen, the box waits."""
    length = last - first + 1
    rows = np.full((length, 5), np.nan)
    for track in tracks:
        if track.person not in people:
            continue
        a, b = max(first, track.first), min(last, track.last)
        if a > b:
            continue
        new = track.boxes[a - track.first : b - track.first + 1]
        rows[a - first : b - first + 1] = _around_both(rows[a - first : b - first + 1], new)
    known = np.flatnonzero(~np.isnan(rows[:, 0]))
    if len(known) == 0:
        raise ValueError("Nobody of these people is visible here.")
    return np.stack([np.interp(np.arange(length), known, rows[known, k]) for k in range(5)], axis=1)


def _around_both(old: Values, new: Values) -> Values:
    left = np.fmin(old[:, 0], new[:, 0])
    top = np.fmin(old[:, 1], new[:, 1])
    right = np.fmax(old[:, 0] + old[:, 2], new[:, 0] + new[:, 2])
    bottom = np.fmax(old[:, 1] + old[:, 3], new[:, 1] + new[:, 3])
    eyes = np.fmin(old[:, 4], new[:, 4])
    joined: Values = np.stack([left, top, right - left, bottom - top, eyes], axis=1)
    return joined


def as_data(track: Track) -> TrackData:
    return TrackData(
        shot=track.shot,
        person=track.person,
        first=track.first,
        boxes=[tuple(row) for row in track.boxes.round(4).tolist()],
        talking=track.talking.round(3).tolist(),
    )


def from_data(data: TrackData) -> Track:
    return Track(
        shot=data.shot,
        first=data.first,
        boxes=np.array(data.boxes, float),
        score=1.0,
        person=data.person,
        talking=np.array(data.talking, float),
    )
