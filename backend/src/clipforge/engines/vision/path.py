"""Moves the vertical window over the picture, like a calm camera operator.

The window stands still as long as the face stays near its middle. When the face leaves
this comfort zone, the window follows with a soft start and a soft end. Nothing here
looks at pictures, so every rule can be tested with plain numbers.
"""

from collections.abc import Sequence

import numpy as np

from clipforge.engines.vision.tracks import Mask, Track, Values
from clipforge.engines.vision.types import Point, Window

VERTICAL = 9 / 16
HALF = 9 / 8  # One half of a split screen.

# The face may move this far from the middle before the window follows, as a part of the
# window's width.
_COMFORT = 0.12
# Space that always stays between a face and the edge of the window.
_AIR = 0.03
_SOFT_SECONDS = 0.35

# The eyes are a third of the way down, as in most films.
_EYE_LINE = 0.36
_EYE_LINE_HALF = 0.42

# A small face is brought closer, until it fills this part of the window's height.
_GOOD_FACE = 0.19
_GOOD_FACE_HALF = 0.30
# Closer than this, the picture would become visibly soft in a Full HD export.
_FEWEST_LINES = 800
_FEWEST_LINES_HALF = 480
_CLOSEST = 2.0

# Points closer to a straight line than this are left out. Less than one pixel.
_EXACT = 0.0004


def window_size(shape: float, aspect: float, height: float = 1.0) -> tuple[float, float]:
    """Width and height of a window with this shape, as parts of the picture."""
    width = height * shape / aspect
    if width > 1:
        return 1.0, aspect / shape
    return width, height


def fits_together(tracks: Sequence[Track], aspect: float) -> bool:
    """Can one window show all these faces, also when they move?"""
    width, _ = window_size(VERTICAL, aspect)
    left = min(float(np.percentile(t.boxes[:, 0], 5)) for t in tracks)
    right = max(float(np.percentile(t.boxes[:, 0] + t.boxes[:, 2], 95)) for t in tracks)
    return right - left <= width * (1 - 4 * _AIR)


def follow(
    boxes: Values,
    *,
    lines: int,
    aspect: float,
    rate: float,
    start_ms: int,
    is_half: bool = False,
    face: float | None = None,
    room: float = 1.0,
) -> Window:
    """The way of one window that keeps a face, or several, in view.

    `boxes` has a row for each picture: x, y, width, height, eyes. `lines` is the height
    of the video in pixels. `face` is the usual height of the face in the whole shot, so
    that the same person always gets the same size. `room` limits the width, so that in a
    split screen the neighbour stays outside.
    """
    usual = float(np.median(boxes[:, 3])) if face is None else face
    width, height = _choose_size(usual, boxes, lines, aspect, is_half, room)
    left, right = boxes[:, 0], boxes[:, 0] + boxes[:, 2]
    top, bottom = boxes[:, 1], boxes[:, 1] + boxes[:, 3]
    eye_line = _EYE_LINE_HALF if is_half else _EYE_LINE
    x = _glide((left + right) / 2 - width / 2, left, right, width, rate)
    y = _glide(boxes[:, 4] - eye_line * height, top, bottom, height, rate)
    times = start_ms + np.arange(len(boxes)) * 1000 / rate
    return Window(width=round(width, 5), height=round(height, 5), points=_few_points(times, x, y))


def _choose_size(
    face: float, boxes: Values, lines: int, aspect: float, is_half: bool, room: float
) -> tuple[float, float]:
    if is_half:
        closest = max(_FEWEST_LINES_HALF / lines, 1 / _CLOSEST / 2)
        height = min(1.0, max(face / _GOOD_FACE_HALF, min(1.0, closest)))
        width, height = window_size(HALF, aspect, height)
        # Not wider than the space up to the neighbour, but the face must fit.
        limit = max(room, 1.6 * float(np.median(boxes[:, 2])))
        return (width, height) if width <= limit else (limit, height * limit / width)
    width, height = window_size(VERTICAL, aspect)
    closest = max(_FEWEST_LINES / lines, 1 / _CLOSEST)
    closer = min(1.0, max(face / _GOOD_FACE / height, min(1.0, closest)))
    return width * closer, height * closer


def _glide(wish: Values, low_edge: Values, high_edge: Values, size: float, rate: float) -> Values:
    """From where the window should be to where it is, without nervous movements."""
    if size >= 1:
        return np.zeros(len(wish))
    face = float(np.median(high_edge - low_edge))
    comfort = max(0.0, min(_COMFORT * size, (size - face) / 2 - _AIR * size))
    way = _soften(_stand_still(wish, comfort), _SOFT_SECONDS * rate)
    # Whatever happens, the whole face stays inside. A face wider than the window is
    # centred.
    air = np.clip((size - (high_edge - low_edge)) / 2, 0, _AIR * size)
    lowest, highest = high_edge + air - size, low_edge - air
    middle = (lowest + highest) / 2
    way = np.where(lowest > highest, middle, np.clip(way, lowest, highest))
    held: Values = np.clip(way, 0, 1 - size)
    return held


def _stand_still(wish: Values, comfort: float) -> Values:
    """Replace the wish by as few resting places as possible."""
    rests = np.empty(len(wish))
    begin = 0
    low = high = wish[0]
    for index, value in enumerate(wish):
        new_low, new_high = min(low, value), max(high, value)
        if new_high - new_low > 2 * comfort:
            rests[begin:index] = (low + high) / 2
            begin, new_low, new_high = index, value, value
        low, high = new_low, new_high
    rests[begin:] = (low + high) / 2
    return rests


def _soften(way: Values, width: float) -> Values:
    """A step becomes a soft movement. This is a Gaussian filter."""
    reach = int(3 * width)
    if reach < 1 or len(way) < 2:
        return way
    bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) / width) ** 2)
    padded = np.pad(way, reach, mode="edge")
    soft: Values = np.convolve(padded, bell / bell.sum(), mode="valid")
    return soft


def _few_points(times: Values, x: Values, y: Values) -> list[Point]:
    """Keep only the points where the direction changes (Ramer, Douglas and Peucker)."""
    keep = {0, len(times) - 1}
    open_spans = [(0, len(times) - 1)]
    while open_spans:
        a, b = open_spans.pop()
        if b - a < 2:
            continue
        part = (times[a : b + 1] - times[a]) / (times[b] - times[a])
        distance = np.maximum(
            np.abs(x[a : b + 1] - (x[a] + part * (x[b] - x[a]))),
            np.abs(y[a : b + 1] - (y[a] + part * (y[b] - y[a]))),
        )
        worst = int(np.argmax(distance))
        if distance[worst] > _EXACT:
            keep.add(a + worst)
            open_spans += [(a, a + worst), (a + worst, b)]
    points = [
        Point(time_ms=int(times[i]), x=round(float(x[i]), 5), y=round(float(y[i]), 5))
        for i in sorted(keep)
    ]
    return points[:1] if all((p.x, p.y) == (points[0].x, points[0].y) for p in points) else points


def stay_in_middle(aspect: float, time_ms: int) -> Window:
    return stay_at(0.5, 0.5, aspect, time_ms)


def stay_at(x: float, y: float, aspect: float, time_ms: int) -> Window:
    """A window that does not move, with its middle at this place if possible."""
    width, height = window_size(VERTICAL, aspect)
    point = Point(
        time_ms=time_ms,
        x=round(min(max(x - width / 2, 0), 1 - width), 5),
        y=round(min(max(y - height / 2, 0), 1 - height), 5),
    )
    return Window(width=round(width, 5), height=round(height, 5), points=[point])


def holds_face(window: Window, times: Values, boxes: Values) -> Mask:
    """For each moment: is the whole face inside the window?"""
    corners = np.array([window.at(float(time)) for time in times]).reshape(-1, 2)
    tiny = 0.001
    inside: Mask = (
        (boxes[:, 0] >= corners[:, 0] - tiny)
        & (boxes[:, 0] + boxes[:, 2] <= corners[:, 0] + window.width + tiny)
        & (boxes[:, 1] >= corners[:, 1] - tiny)
        & (boxes[:, 1] + boxes[:, 3] <= corners[:, 1] + window.height + tiny)
    )
    return inside
