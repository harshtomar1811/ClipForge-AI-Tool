"""Finds camera cuts.

A shot is a run of pictures from one camera without a cut. Every other step works on one
shot at a time: a face that is on the left before a cut can be anywhere after it.
"""

import itertools
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

import cv2
import numpy as np
from scenedetect.common import FrameTimecode
from scenedetect.detectors import AdaptiveDetector
from scenedetect.stats_manager import StatsManager

from clipforge.engines.media.tools import Tools
from clipforge.engines.vision.frames import Film, Picture, read_pictures, shrink

# Small pictures are enough to see a cut, and much faster.
_LOOK_SIZE = 320

# A cut changes the picture this much more than the pictures around it. Compared with its
# neighbours, a fast camera move is nothing special, and a cut is.
_STANDS_OUT = 3.0
_LEAST_CHANGE = 14.0

# Cuts closer together than this belong to one effect. Only the clearest one counts.
SHORTEST_SHOT_MS = 300

# Many videos repeat pictures, for example 12 per second stored as 30. Between two
# repeated pictures nothing changes, and every normal movement then looks like a cut. So
# repeated pictures are left out, but at most three in a row: a slide that stands still
# is a real rest.
_NO_CHANGE = 0.3
_MOST_LEFT_OUT = 3

# After a flash, the same picture comes back. After a cut, it does not.
_FLASH_FRAMES = 6
_CAME_BACK = 0.35


# The number of a picture, and how much it differs from the one before.
_Scored = tuple[int, float]


@dataclass(frozen=True, slots=True)
class Cut:
    """The moment of the first picture after a cut, and how clear the cut is."""

    time_ms: int
    score: float


def find_cuts(
    tools: Tools,
    film: Film,
    *,
    start_ms: int = 0,
    end_ms: int,
    on_progress: Callable[[float], None] = lambda _: None,
) -> list[Cut]:
    """Every hard cut between two times, in order."""
    rate = float(film.rate)
    stats = StatsManager()
    detector = AdaptiveDetector(
        adaptive_threshold=_STANDS_OUT,
        min_content_val=_LEAST_CHANGE,
        min_scene_len=1,
    )
    detector.stats_manager = stats
    size = film.fit(_LOOK_SIZE)
    total = max(1, round((end_ms - start_ms) / 1000 * rate))

    found: list[FrameTimecode] = []
    # The last pictures, very small. They tell a flash from a cut.
    recent: deque[tuple[int, Picture]] = deque(maxlen=40)
    surroundings: dict[int, tuple[Picture, Picture, Picture]] = {}
    waiting: list[int] = []
    last_seen: Picture | None = None
    left_out = 0
    first = film.first_at(start_ms)
    for number, picture in enumerate(
        read_pictures(tools, film, size=size, start_ms=start_ms, end_ms=end_ms), start=first
    ):
        recent.append((number, shrink(picture, 32, 18)))
        if number % 50 == 0:
            on_progress(min(1.0, (number - first) / total))
        while waiting and number >= waiting[0] + _FLASH_FRAMES:
            surroundings[waiting[0]] = _around(recent, waiting[0])
            waiting.pop(0)
        if (
            last_seen is not None
            and left_out < _MOST_LEFT_OUT
            and cv2.absdiff(picture, last_seen).mean() < _NO_CHANGE
        ):
            left_out += 1
            continue
        last_seen, left_out = picture, 0
        for cut in detector.process_frame(FrameTimecode(number, film.rate), picture):
            found.append(cut)
            waiting.append(cut.frame_num)
    for cut_number in waiting:
        surroundings[cut_number] = _around(recent, cut_number)

    scored = [
        (number, float(stats.get_metrics(cut, ["content_val"])[0] or 0.0))
        for cut in found
        if (number := cut.frame_num) > first
    ]
    cuts = []
    for group in _close_together(scored, SHORTEST_SHOT_MS / 1000 * rate):
        before, changed, _ = surroundings[group[0][0]]
        after = surroundings[group[-1][0]][2]
        if _difference(before, after) < _CAME_BACK * _difference(before, changed):
            continue  # A flash. The same picture came back.
        number, score = max(group, key=lambda cut: cut[1])
        cuts.append(Cut(time_of(number, film.rate), round(score, 1)))
    return cuts


def _close_together(
    cuts: list[tuple[int, float]], distance: float
) -> list[list[tuple[int, float]]]:
    groups: list[list[tuple[int, float]]] = []
    for cut in cuts:
        if groups and cut[0] - groups[-1][-1][0] < distance:
            groups[-1].append(cut)
        else:
            groups.append([cut])
    return groups


def _around(recent: deque[tuple[int, Picture]], cut: int) -> tuple[Picture, Picture, Picture]:
    """The last picture before a cut, the first one after it, and one a little later."""
    pictures = dict(recent)
    after = max(number for number in pictures if number <= cut + _FLASH_FRAMES)
    before = max((n for n in pictures if n < cut), default=min(pictures))
    return pictures[before], pictures[cut], pictures[after]


def _difference(a: Picture, b: Picture) -> float:
    return float(np.abs(a.astype(np.int16) - b).mean())


def time_of(number: int, rate: Fraction) -> int:
    """When picture `number` appears, in milliseconds.

    Always rounded down. Then the picture itself is never before this time, and the
    picture in front of it always is.
    """
    return int(number * 1000 * rate.denominator // rate.numerator)


def refine_cut(tools: Tools, film: Film, time_ms: int) -> int:
    """The exact time of a cut in a video with more pictures per second.

    Cuts are searched in the preview, which has at most 30 pictures per second. If the
    video has 60, the cut can be one picture earlier or later, and the wrong crop would
    be visible for that one picture.
    """
    reach = 2 * round(1000 / 30)
    first = max(0, int((time_ms - reach) * film.rate / 1000))
    pictures = [
        shrink(picture, 64, 36)
        for picture in read_pictures(
            tools,
            film,
            size=film.fit(_LOOK_SIZE),
            start_ms=time_of(first, film.rate),
            end_ms=time_ms + reach,
        )
    ]
    changes = [_difference(a, b) for a, b in itertools.pairwise(pictures)]
    if not changes:
        return time_ms
    return time_of(first + int(np.argmax(changes)) + 1, film.rate)
