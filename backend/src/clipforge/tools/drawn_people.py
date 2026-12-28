"""Draws a talk show with invented people, for tests with known answers.

Nobody can say for a real video, exactly to the picture, who speaks when. Here the
computer draws the people, so it knows. Their mouths open with the loudness of the sound.
The faces are simple, but both the face detector and the speaking model accept them.
Nobody real is shown.
"""

import json
import math
import wave
from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from clipforge.engines.media.tools import SAFE_INPUT, Tools, ffmpeg
from clipforge.engines.speech.types import Turn
from clipforge.engines.speech.voice import SAMPLE_RATE, Sound, read_sound
from clipforge.engines.vision.frames import Picture, shrink, write_pictures
from clipforge.tools.sample_stories import FOLDER as SAMPLES

WIDTH, HEIGHT = 1280, 720

# Colours are blue, green, red.
_LOOKS = (
    {"skin": (140, 170, 215), "hair": (30, 35, 45), "shirt": (120, 70, 40)},
    {"skin": (95, 125, 170), "hair": (20, 20, 25), "shirt": (40, 40, 90)},
    {"skin": (150, 185, 230), "hair": (60, 90, 130), "shirt": (60, 110, 60)},
)


@dataclass(frozen=True, slots=True)
class Person:
    """One drawn person. `x` and `y` are the middle of the face, in pixels."""

    look: int
    x: float
    y: float
    # From the chin to the hair, in pixels.
    size: float
    # Walks to this place until the end of the take.
    walks_to: float | None = None


@dataclass(frozen=True, slots=True)
class Take:
    """One shot of the drawn show."""

    seconds: float
    people: tuple[Person, ...] = ()
    kind: Literal["camera", "slides"] = "camera"
    # Takes from the same camera show the same room.
    camera: int = 0


@dataclass(slots=True)
class DrawnFilm:
    path: Path
    rate: int
    length_ms: int
    # The first picture of every take except the first.
    cuts: list[int]
    takes: list[Take]
    turns: list[Turn] = field(default_factory=list)

    @property
    def cut_times(self) -> list[int]:
        return [cut * 1000 // self.rate for cut in self.cuts]

    def take_at(self, time_ms: float) -> Take:
        index = sum(time_ms >= cut for cut in self.cut_times)
        return self.takes[index]


def load_voices(tools: Tools, folder: Path, times: int = 1) -> tuple[Path, list[Turn], int]:
    """A short conversation of two computer voices, several times in a row.

    The voices come from the free program Flite. Returns the file, who speaks when, and
    the length.
    """
    path = folder / "voices.wav"
    ffmpeg(
        tools,
        [
            *(*_ogg_input(), "-stream_loop", str(times - 1)),
            *("-i", str(SAMPLES / "two_voices.ogg"), "-ac", "1", "-ar", str(SAMPLE_RATE)),
            *("-f", "wav", str(path)),
        ],
    )
    with wave.open(str(path)) as file:
        length = file.getnframes() * 1000 // SAMPLE_RATE
    lines = json.loads((SAMPLES / "two_voices.json").read_text(encoding="utf-8"))
    turns = [
        Turn(
            speaker=line["speaker"],
            start_ms=line["start_ms"] + number * length // times,
            end_ms=line["end_ms"] + number * length // times,
        )
        for number in range(times)
        for line in lines
    ]
    return path, turns, length


def small_show(tools: Tools, folder: Path) -> tuple[tuple[Take, ...], Path, list[Turn]]:
    """A show of 24 seconds with every situation that matters."""
    path, turns, _ = load_voices(tools, folder)
    left, right = Person(0, 330, 340, 170), Person(1, 950, 350, 170)
    takes = (
        # One person who walks from left to right.
        Take(6, (Person(0, 350, 330, 220, walks_to=900),), camera=0),
        # Two people who take turns. The left one only ends a sentence at the beginning.
        Take(12, (left, right), camera=1),
        # A slide. Nobody is visible, but a voice is heard.
        Take(3, (), "slides"),
        # Close, only the second one, who says the end of his sentence.
        Take(3, (Person(1, 640, 330, 260),), camera=2),
    )
    return takes, path, turns


def _ogg_input() -> tuple[str, ...]:
    # Our own file. Uploads can never be of this type.
    return (*SAFE_INPUT[:2], "-format_whitelist", "ogg")


def draw_film(
    tools: Tools,
    output: Path,
    takes: Sequence[Take],
    sound: Path,
    turns: Sequence[Turn],
    *,
    rate: int = 25,
    size: tuple[int, int] = (WIDTH, HEIGHT),
) -> DrawnFilm:
    """Draw every picture and join them with the sound. Person `look` speaks with that voice."""
    counts = [round(take.seconds * rate) for take in takes]
    openings = _mouths(read_sound(sound), turns, sum(counts), rate)
    number = 0
    with write_pictures(
        tools, output, size=size, rate=Fraction(rate), sound=sound, quality=20
    ) as add:
        for take, count in zip(takes, counts, strict=True):
            backdrop = _slide() if take.kind == "slides" else _room(take.camera)
            for step in range(count):
                picture = _draw(take, backdrop, step / max(1, count - 1), number, openings, rate)
                add(picture if size == (WIDTH, HEIGHT) else shrink(picture, *size))
                number += 1
    cuts = [int(n) for n in np.cumsum(counts)[:-1]]
    return DrawnFilm(output, rate, number * 1000 // rate, cuts, list(takes), list(turns))


def _mouths(sound: Sound, turns: Sequence[Turn], count: int, rate: int) -> dict[int, list[float]]:
    """How far each mouth is open, from 0 to 1. Only during a person's own turns."""
    step = SAMPLE_RATE // rate
    loud = np.array(
        [
            math.sqrt(float(np.mean(sound[i * step : (i + 1) * step] ** 2)))
            if (i + 1) * step <= len(sound)
            else 0.0
            for i in range(count)
        ]
    )
    open_wide = np.clip(loud / max(1e-6, float(np.percentile(loud[loud > 0.001], 92))), 0, 1)
    result: dict[int, list[float]] = {}
    for look in {turn.speaker for turn in turns}:
        mask = np.zeros(count)
        for turn in turns:
            if turn.speaker == look:
                mask[turn.start_ms * rate // 1000 : turn.end_ms * rate // 1000 + 1] = 1
        result[look] = [float(value) for value in open_wide * mask]
    return result


def place_of(person: Person, progress: float, number: int, rate: int) -> tuple[float, float]:
    """Nobody sits completely still."""
    time = number / rate
    x = person.x if person.walks_to is None else person.x + progress * (person.walks_to - person.x)
    sway = person.size / 60
    phase = person.look * 2.1
    return (
        x + sway * (3 * math.sin(0.9 * time + phase) + 2 * math.sin(2.3 * time + 2 * phase)),
        person.y + sway * 2 * math.sin(1.3 * time + phase),
    )


def _draw(
    take: Take,
    backdrop: Picture,
    progress: float,
    number: int,
    openings: dict[int, list[float]],
    rate: int,
) -> Picture:
    picture = backdrop.copy()
    for person in take.people:
        x, y = place_of(person, progress, number, rate)
        opening = openings.get(person.look, [])
        mouth = opening[number] if number < len(opening) else 0.0
        blinks = (number + 37 * person.look) % (4 * rate) < 0.15 * rate
        if take.kind == "slides":
            _corner_camera(picture, person, x, y, mouth, blinks)
        else:
            draw_person(picture, person.look, x, y, person.size, mouth, blinks=blinks)
    if take.kind == "camera":
        # The noise of a camera, a little different in every picture.
        noise = np.random.default_rng(number).normal(0, 2.5, (HEIGHT // 2, WIDTH // 2, 1))
        grain = np.repeat(np.repeat(noise, 2, axis=0), 2, axis=1)
        soft = cv2.GaussianBlur(picture, (0, 0), 1.1)
        return np.clip(soft + grain, 0, 255).astype(np.uint8)
    return picture


def _room(camera: int) -> Picture:
    """A plain wall with a lamp. Every camera sees another part of the room."""
    colours = ((122, 60), (70, 120), (95, 40), (60, 90))
    top, bottom = colours[camera % len(colours)]
    wall = np.linspace(top, bottom, HEIGHT)[:, None, None] * np.array([1.2, 1.0, 0.9])
    room = np.broadcast_to(np.clip(wall, 0, 255), (HEIGHT, WIDTH, 3)).astype(np.uint8).copy()
    lamp = (200 + 330 * camera) % WIDTH
    cv2.circle(room, (lamp, 130), 60, (150, 200, 230), -1, cv2.LINE_AA)
    cv2.rectangle(room, (0, 640), (WIDTH, HEIGHT), (50, 60, 80), -1)
    return room


def _slide() -> Picture:
    slide = np.full((HEIGHT, WIDTH, 3), 252, np.uint8)
    cv2.rectangle(slide, (0, 0), (WIDTH, 90), (120, 60, 30), -1)
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(slide, "Quarterly results", (50, 62), font, 1.4, (255, 255, 255), 3, cv2.LINE_AA)
    for row in range(7):
        text = f"{row + 1}. Item number {row + 1} with a longer explanation"
        cv2.putText(slide, text, (60, 160 + 75 * row), font, 1.0, (40, 40, 40), 2, cv2.LINE_AA)
    return slide


def _corner_camera(
    slide: Picture, person: Person, x: float, y: float, mouth: float, blinks: bool
) -> None:
    """The small picture of the presenter that recording programs put into a corner."""
    half = int(person.size * 0.95)
    left, top = int(person.x) - half, int(person.y) - half
    room = _room(1)[200 : 200 + 2 * half, 300 : 300 + 2 * half].copy()
    draw_person(room, person.look, x - left, y - top, person.size, mouth, blinks=blinks)
    target = slide[max(0, top) : top + 2 * half, max(0, left) : left + 2 * half]
    target[:] = room[: target.shape[0], : target.shape[1]]


def draw_person(
    picture: Picture, look: int, x: float, y: float, size: float, mouth: float, *, blinks: bool
) -> None:
    colours = _LOOKS[look % len(_LOOKS)]
    skin, hair, shirt = colours["skin"], colours["hair"], colours["shirt"]
    shade = _brighter(skin, 0.72)
    unit = size / 100

    def oval(
        dx: float, dy: float, wide: float, high: float, colour: tuple[int, ...], angle: float = 0
    ) -> None:
        # Sixteenths of a pixel, so that small movements are smooth.
        centre = (round((x + dx * unit) * 16), round((y + dy * unit) * 16))
        axes = (max(1, round(wide * unit * 16)), max(1, round(high * unit * 16)))
        cv2.ellipse(picture, centre, axes, angle, 0, 360, colour, -1, cv2.LINE_AA, 4)

    oval(0, 118, 88, 60, shirt)
    neck = (int(x - 17 * unit), int(y + 30 * unit)), (int(x + 17 * unit), int(y + 75 * unit))
    cv2.rectangle(picture, *neck, shade, -1)
    oval(0, -14, 46, 52, hair)
    for side in (-1, 1):
        oval(side * 38, 3, 6, 11, shade)
    oval(0, 0, 37, 50, skin)
    oval(0, 8, 30, 36, _brighter(skin, 1.08))
    oval(0, -42, 36, 18, hair)
    for side in (-1, 1):
        oval(side * 15, -8, 9, 5, shade)
        if not blinks:
            oval(side * 15, -7.5, 7.5, 4.2, (235, 240, 245))
            oval(side * 15, -7.5, 3.6, 3.8, (50, 60, 80))
            oval(side * 15, -7.5, 1.8, 1.8, (15, 15, 15))
        oval(side * 15, -17, 10, 2.6, hair, side * 6)
    oval(0, 12, 6, 4, shade)
    oval(0, 9, 4.4, 6, _brighter(skin, 1.08))
    for side in (-1, 1):
        oval(side * 3, 13, 1.5, 1, (40, 50, 70))
    oval(0, 27, 14 - 2 * mouth, 3.6 + 8 * mouth, (95, 95, 185))
    if mouth > 0.05:
        oval(0, 27, 11 - 2 * mouth, 7.6 * mouth, (35, 25, 55))
        oval(0, 27 - 4.6 * mouth, 7, 1.8 * mouth, (225, 232, 238))
    else:
        oval(0, 27, 11, 0.7, (60, 55, 120))


def _brighter(colour: tuple[int, ...], factor: float) -> tuple[int, ...]:
    return tuple(min(255, int(part * factor)) for part in colour)
