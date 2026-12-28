"""Makes films whose every moment is known, and measures finished clips.

The beeper film flashes white and beeps at every full second. In a finished clip, each
flash and each beep must be exactly where the plan says, also after many cuts.
"""

import math
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np
import numpy.typing as npt

from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import EditPlan
from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools, ffmpeg
from clipforge.engines.render.sound import RATE, RAW
from clipforge.engines.render.types import Colours, Size, SourceVideo
from clipforge.engines.vision.frames import Film, read_pictures

BEEP_MS = 40


def make_beeper(
    tools: Tools, path: Path, seconds: int, *, size: Size, rate: Fraction = Fraction(30)
) -> SourceVideo:
    """A moving test picture with a white flash and a beep at every full second."""
    picture = f"testsrc2=size={size.width}x{size.height}:rate={rate}:duration={seconds}"
    # The picture that is shown at the full second, and no other one.
    flash = f"lt(mod(t+0.0005,1),{float(1 / rate):.6f})"
    sound = (
        f"aevalsrc='0.5*sin(2*PI*1000*t)*lt(mod(t,1),{BEEP_MS / 1000})+0.004*random(0)'"
        f":s={RATE}:d={seconds}"
    )
    ffmpeg(
        tools,
        [
            *("-f", "lavfi", "-i", picture, "-f", "lavfi", "-i", sound),
            "-vf",
            f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,eq=saturation=0.6,"
            f"drawbox=t=fill:color=white:enable='{flash}'",
            *("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"),
            *("-color_range", "tv"),
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"),
            *("-c:a", "aac", "-b:a", "192k", "-ac", "2", str(path)),
        ],
    )
    return SourceVideo(path, size.width, size.height, rate, 0, 1, Colours())


@dataclass(frozen=True, slots=True)
class Sync:
    """Differences in milliseconds. Positive: later than planned."""

    flashes: list[float]
    beeps: list[float]

    @property
    def apart(self) -> list[float]:
        """How far picture and sound are from each other, at each second."""
        return [beep - flash for flash, beep in zip(self.flashes, self.beeps, strict=True)]


def measure_sync(tools: Tools, path: Path, size: Size, time: TimeMap) -> Sync:
    """Look for every flash and every beep that the plan has kept."""
    flashes, beeps = find_flashes(tools, path, size, time.rate), find_beeps(tools, path)
    result = Sync([], [])
    last = time.pieces[-1].end * 1000 / time.rate
    for second in range(int(last // 1000) + 1):
        moment = second * 1000
        # Beside a cut, half of the beep is missing.
        places = [time.to_output(moment + shift) for shift in (-50, 0, BEEP_MS + 50)]
        if None in places or places[1] is None:
            continue
        if abs((places[2] or 0) - (places[0] or 0) - BEEP_MS - 100) > 1:
            continue
        # At 29.97 pictures a second, none falls exactly on the second. The next one does.
        shown = time.to_output(math.ceil(moment * time.rate / 1000 - 0.01) * 1000 / time.rate)
        if shown is None:
            continue
        flash = _nearest(flashes, shown)
        beep = _nearest(beeps, places[1])
        result.flashes.append(flash - shown)
        result.beeps.append(beep - places[1])
    return result


def _nearest(times: Sequence[float], wanted: float) -> float:
    return min(times, key=lambda time: abs(time - wanted), default=1e6)


def find_flashes(tools: Tools, path: Path, size: Size, rate: Fraction) -> list[float]:
    small = (size.width // 30 * 2, size.height // 30 * 2)
    film = Film(path, size.width, size.height, rate)
    times = []
    for number, picture in enumerate(read_pictures(tools, film, size=small)):
        # The middle, because in some layouts the borders are darker.
        middle = picture[small[1] * 2 // 5 : small[1] * 3 // 5]
        if middle.min(axis=2).mean() > 200:
            times.append(float(number * 1000 / rate))
    return times


def read_all_sound(tools: Tools, path: Path) -> npt.NDArray[np.float32]:
    done = subprocess.run(  # noqa: S603 - a list of arguments, no shell
        [tools.ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0", *RAW, "pipe:1"],
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        raise EngineError("unreadable", done.stderr.decode("utf-8", "replace")[-200:])
    return np.frombuffer(done.stdout, "<f4").reshape(-1, 2)


def find_beeps(tools: Tools, path: Path) -> list[float]:
    """The beginning of every beep, in milliseconds."""
    loud = np.abs(read_all_sound(tools, path)[:, 0])
    limit = 0.35 * float(np.percentile(loud, 99.5))
    places = np.flatnonzero(loud > limit)
    if len(places) == 0:
        return []
    first = np.concatenate([[True], np.diff(places) > RATE // 5])
    return [float(place) * 1000 / RATE for place in places[first]]


def measure_captions(
    tools: Tools, path: Path, size: Size, plan: EditPlan, time: TimeMap, colour: tuple[int, ...]
) -> list[float]:
    """For each word: how much later than planned it lights up, in milliseconds.

    The film must be dark, so that only the words have the colour (blue, green, red).
    """
    small = (size.width // 8 * 2, size.height // 8 * 2)
    film = Film(path, size.width, size.height, time.rate)
    changes, before = [], np.zeros((small[1], small[0]), bool)
    for number, picture in enumerate(read_pictures(tools, film, size=small)):
        distance = np.abs(picture.astype(int) - np.array(colour)).max(axis=2)
        lit = distance < 70
        together, either = (lit & before).sum(), (lit | before).sum()
        if either and together < 0.5 * either and lit.any():
            changes.append(float(number * 1000 / time.rate))
        before = lit
    places = [time.near(word.start_ms) for word in plan.words]
    return [min((c - place for c in changes), key=abs, default=1e6) for place in places]


def text_width(picture: npt.NDArray[np.uint8]) -> int:
    """How many columns of a dark picture hold bright letters."""
    columns = np.flatnonzero((picture.min(axis=2) > 150).any(axis=0))
    return int(columns[-1] - columns[0] + 1) if len(columns) else 0


def cuts_inside_words(plan: EditPlan, time: TimeMap) -> int:
    """How often a cut takes away a part of a word that stays. The goal is 0."""
    wrong = 0
    for word in plan.words:
        start, end = time.to_output(word.start_ms), time.to_output(word.end_ms)
        is_gone = time.near(word.end_ms) - time.near(word.start_ms) < 2000 / float(time.rate)
        if is_gone:
            continue
        shown = (end - start) if start is not None and end is not None else 0.0
        wrong += abs(shown - word.length_ms) > 2
    return wrong
