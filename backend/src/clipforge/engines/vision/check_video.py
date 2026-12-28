"""Draws what ClipForge saw and decided, as a video.

On the left is the original with a box around every face and the window that was chosen.
On the right is the vertical picture that comes out. Below, a curve for every person
shows how much the speaking model believed in them.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

import cv2
import numpy as np

from clipforge.engines.media.tools import Tools
from clipforge.engines.vision.frames import Film, Picture, read_pictures, shrink, write_pictures
from clipforge.engines.vision.framing import RATE
from clipforge.engines.vision.types import FramingFile, Layout, Part, TrackData, Window

SIZE = (1280, 720)
_VERTICAL = (404, 720)
_LEFT_WIDTH = SIZE[0] - _VERTICAL[0] - 12
_CURVES_HEIGHT = 200

# Blue, green, red. Every person keeps one colour.
COLOURS = ((250, 139, 167), (56, 189, 248), (113, 222, 74), (36, 146, 251), (200, 120, 240))
_WINDOW_COLOUR = (255, 255, 255)
_QUIET = (120, 110, 105)
_FONT = cv2.FONT_HERSHEY_SIMPLEX


def make_vertical(picture: Picture, part: Part, time_ms: float, size: tuple[int, int]) -> Picture:
    """The vertical picture for one moment. Quick, for checking only."""
    width, height = size
    if part.layout == Layout.FIT:
        return _fit(picture, size)
    cuts = [
        _cut(picture, window, time_ms, (width, height // len(part.windows)))
        for window in part.windows
    ]
    return np.concatenate(cuts)


def _cut(picture: Picture, window: Window, time_ms: float, size: tuple[int, int]) -> Picture:
    height, width = picture.shape[:2]
    x, y = window.at(time_ms)
    # Parts of a pixel are possible. Whole pixels would make slow movements tremble.
    across, down = window.width * width / size[0], window.height * height / size[1]
    move = np.array(
        [
            [across, 0, x * width + across / 2 - 0.5],
            [0, down, y * height + down / 2 - 0.5],
        ],
        np.float32,
    )
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    cut = cv2.warpAffine(picture, move, size, flags=flags, borderMode=cv2.BORDER_REPLICATE)
    return np.asarray(cut, np.uint8)


def _fit(picture: Picture, size: tuple[int, int]) -> Picture:
    """The whole picture over a large, blurred and darker copy of itself."""
    width, height = size
    own_height, own_width = picture.shape[:2]
    factor = min(width / own_width, height / own_height)
    inner = shrink(picture, round(own_width * factor), round(own_height * factor))
    # Blurring a tiny copy looks the same and is a hundred times faster.
    reach = own_height * width / height / 2
    middle = own_width / 2
    tiny = picture[:, max(0, int(middle - reach)) : int(middle + reach) + 1]
    soft = cv2.GaussianBlur(shrink(tiny, 36, 64), (0, 0), 3)
    back = np.asarray(cv2.resize(soft, size, interpolation=cv2.INTER_CUBIC) * 0.55, np.uint8)
    top, left = (height - inner.shape[0]) // 2, (width - inner.shape[1]) // 2
    back[top : top + inner.shape[0], left : left + inner.shape[1]] = inner
    return back


def make_check_video(
    tools: Tools,
    film: Film,
    framing: FramingFile,
    parts: Sequence[Part],
    names: Sequence[str],
    output: Path,
    on_progress: Callable[[float], None],
) -> None:
    left_size = (_LEFT_WIDTH, min(500, round(_LEFT_WIDTH / film.aspect / 2) * 2))
    left_size = (round(left_size[1] * film.aspect / 2) * 2, left_size[1])
    curves = _draw_curves(framing, parts, names)
    length = framing.end_ms - framing.start_ms
    total = max(1, int(length / 1000 * film.rate))
    pictures = read_pictures(
        tools,
        film,
        size=film.fit(1280),
        start_ms=framing.start_ms,
        end_ms=framing.end_ms,
    )
    with write_pictures(
        tools,
        output,
        size=SIZE,
        rate=film.rate,
        sound=film.path,
        sound_start_ms=framing.start_ms,
    ) as add:
        first = film.first_at(framing.start_ms)
        for number, picture in enumerate(pictures, start=first):
            time = float(number * 1000 / film.rate)
            part = part_at(parts, time)
            canvas = np.full((SIZE[1], SIZE[0], 3), 14, np.uint8)
            canvas[:, SIZE[0] - _VERTICAL[0] :] = make_vertical(picture, part, time, _VERTICAL)
            left = shrink(picture, *left_size)
            _draw_boxes(left, framing, part, time, names)
            canvas[: left_size[1], : left_size[0]] = left
            _add_curves(canvas, curves, (time - framing.start_ms) / length)
            _add_words(canvas, part, left_size[1])
            add(canvas)
            on_progress(min(1.0, (number - first) / total))


def part_at(parts: Sequence[Part], time_ms: float) -> Part:
    # A picture may lie less than a millisecond before the time of its cut.
    return next((p for p in parts if time_ms + 0.999 < p.end_ms), parts[-1])


def _row_at(track: TrackData, framing: FramingFile, time_ms: float) -> int | None:
    row = round((time_ms - framing.start_ms) * RATE / 1000) - track.first
    return row if 0 <= row < len(track.boxes) else None


def _draw_boxes(
    picture: Picture, framing: FramingFile, part: Part, time: float, names: Sequence[str]
) -> None:
    height, width = picture.shape[:2]
    for track in framing.tracks:
        shot = framing.shots[track.shot]
        row = _row_at(track, framing, time)
        if row is None or not shot.start_ms <= time + 0.999 < shot.end_ms:
            continue
        x, y, w, h, _ = track.boxes[row]
        colour = COLOURS[track.person % len(COLOURS)]
        talking = track.talking[row]
        corner = (int(x * width), int(y * height))
        opposite = (int((x + w) * width), int((y + h) * height))
        cv2.rectangle(picture, corner, opposite, colour, 3 if talking > 0.5 else 1, cv2.LINE_AA)
        _write(picture, f"{names[track.person]} {talking:.2f}", (corner[0], corner[1] - 8), colour)
    for window in part.windows:
        x, y = window.at(time)
        corner = (int(x * width), int(y * height))
        opposite = (
            int((x + window.width) * width) - 1,
            int((y + window.height) * height) - 1,
        )
        cv2.rectangle(picture, corner, opposite, _WINDOW_COLOUR, 2, cv2.LINE_AA)


def _draw_curves(framing: FramingFile, parts: Sequence[Part], names: Sequence[str]) -> Picture:
    """The whole clip from left to right. The bar below shows who is in the picture."""
    size = (_LEFT_WIDTH, _CURVES_HEIGHT)
    image = np.full((size[1], size[0], 3), 22, np.uint8)
    length = framing.end_ms - framing.start_ms
    floor, ceiling = size[1] - 34, 12

    def place(time_ms: float) -> int:
        return int((time_ms - framing.start_ms) / length * (size[0] - 1))

    for shot in framing.shots[1:]:
        x = place(shot.start_ms)
        cv2.line(image, (x, 0), (x, size[1]), _QUIET, 1)
    for track in framing.tracks:
        times = framing.start_ms + (track.first + np.arange(len(track.talking))) * 1000 / RATE
        line = [
            (place(time), int(floor - value * (floor - ceiling)))
            for time, value in zip(times, track.talking, strict=True)
        ]
        colour = COLOURS[track.person % len(COLOURS)]
        cv2.polylines(image, [np.array(line, np.int32)], False, colour, 1, cv2.LINE_AA)
    for part in parts:
        a, b = place(part.start_ms), place(part.end_ms)
        colours = [COLOURS[p % len(COLOURS)] for p in part.people] or [_QUIET]
        height = 16 // len(colours)
        for index, colour in enumerate(colours):
            y = size[1] - 24 + index * height
            cv2.rectangle(image, (a + 1, y), (b - 1, y + height - 1), colour, -1)
    for person, name in enumerate(names):
        _write(image, name, (10 + 130 * person, 26), COLOURS[person % len(COLOURS)])
    return image


def _add_curves(canvas: Picture, curves: Picture, progress: float) -> None:
    top = SIZE[1] - curves.shape[0]
    canvas[top:, : curves.shape[1]] = curves
    x = int(progress * (curves.shape[1] - 1))
    cv2.line(canvas, (x, top), (x, SIZE[1]), _WINDOW_COLOUR, 1)


def _add_words(canvas: Picture, part: Part, below: int) -> None:
    text = f"{part.layout.value}: {part.reason.value.replace('_', ' ')}"
    if part.is_uncertain:
        text += "  - PLEASE CHECK"
    space = SIZE[1] - _CURVES_HEIGHT
    if space - below >= 16:
        _write(canvas, text, (10, (below + space) // 2 + 6), (225, 225, 225))


def _write(picture: Picture, text: str, place: tuple[int, int], colour: Sequence[int]) -> None:
    place = (max(2, place[0]), max(16, place[1]))
    cv2.putText(picture, text, place, _FONT, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(picture, text, place, _FONT, 0.5, tuple(colour), 1, cv2.LINE_AA)
