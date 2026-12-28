"""Reads the pictures of a video, one after the other.

FFmpeg opens the video and sends plain pictures through a pipe. Only one of them is in
memory at a time. A minute of video in full size would need several gigabytes.
"""

import math
import subprocess
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from clipforge.core.processes import (
    NO_WINDOW,
    ProgramNotFoundError,
    find_program,
    kill_process_tree,
)
from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import SAFE_INPUT, Tools

Picture = npt.NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Film:
    """A video with equal time between its pictures. Our own preview is always one."""

    path: Path
    width: int
    height: int
    rate: Fraction

    @property
    def aspect(self) -> float:
        return self.width / self.height

    def first_at(self, time_ms: float) -> int:
        """The number of the first picture at or after a time."""
        return max(0, math.ceil(time_ms * self.rate / 1000 - Fraction(1, 1000)))

    def fit(self, longest: int) -> tuple[int, int]:
        """The size with this longest side, never larger than the video. Always even."""
        factor = min(1.0, longest / max(self.width, self.height))
        return (
            max(2, round(self.width * factor / 2) * 2),
            max(2, round(self.height * factor / 2) * 2),
        )


def shrink(picture: Picture, width: int, height: int) -> Picture:
    """A smaller copy in which every point is the average of the points it replaces."""
    return np.asarray(cv2.resize(picture, (width, height), interpolation=cv2.INTER_AREA), np.uint8)


def read_pictures(
    tools: Tools,
    film: Film,
    *,
    size: tuple[int, int],
    rate: Fraction | None = None,
    start_ms: int = 0,
    end_ms: int | None = None,
) -> Iterator[Picture]:
    """Every picture between two times, with blue, green and red values.

    Without `rate`, these are the pictures of the video, and the first one has the number
    `film.first_at(start_ms)`. With `rate`, picture number n belongs to the time
    `start_ms` + n / rate, and FFmpeg repeats or leaves out pictures as needed.
    """
    try:
        program = str(find_program(tools.ffmpeg))
    except ProgramNotFoundError as error:
        raise EngineError(
            "ffmpeg_missing",
            "FFmpeg was not found. The System status page shows how to install it.",
        ) from error
    width, height = size
    begin, filters = start_ms / 1000, ""
    if rate:
        # Without a start time, FFmpeg would begin at the first picture that it finds.
        filters = f"fps={rate}:start_time=0,"
    else:
        # Half a picture earlier. Then rounding can never miss the first one.
        begin = max(0.0, float((film.first_at(start_ms) - Fraction(1, 2)) / film.rate))
    span = [] if end_ms is None else ["-t", f"{end_ms / 1000 - begin:.4f}"]
    process = subprocess.Popen(  # noqa: S603 - a list of arguments, no shell
        [
            *(program, "-hide_banner", "-nostdin", "-v", "error"),
            *(*SAFE_INPUT, "-ss", f"{begin:.4f}", *span, "-i", str(film.path)),
            *("-map", "0:v:0", "-vf", f"{filters}scale={width}:{height}:flags=area"),
            *("-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=width * height * 3,
        creationflags=NO_WINDOW,
    )
    assert process.stdout is not None and process.stderr is not None  # noqa: S101
    messages: deque[bytes] = deque(maxlen=20)
    reader = threading.Thread(target=messages.extend, args=(process.stderr,), daemon=True)
    reader.start()
    length = width * height * 3
    count = 0
    try:
        while len(data := process.stdout.read(length)) == length:
            count += 1
            yield np.frombuffer(data, np.uint8).reshape(height, width, 3)
        process.wait()
    finally:
        # Also when the caller stops reading early.
        kill_process_tree(process.pid)
        process.stdout.close()
    reader.join(timeout=2)
    if process.returncode != 0 or count == 0:
        text = b"".join(messages).decode("utf-8", "replace").strip()
        raise EngineError("unreadable", f"The pictures could not be read: {text[-300:]}")


@contextmanager
def write_pictures(
    tools: Tools,
    output: Path,
    *,
    size: tuple[int, int],
    rate: Fraction,
    sound: Path,
    sound_start_ms: int = 0,
    quality: int = 21,
) -> Iterator[Callable[[Picture], None]]:
    """Make a video out of pictures and a piece of sound. Yields a function that adds one.

    Only for check videos and tests. Exports are made by FFmpeg alone, in full quality.
    """
    width, height = size
    # A file and not a pipe: nobody would read it while the pictures are written.
    with tempfile.TemporaryFile() as messages:
        process = subprocess.Popen(  # noqa: S603 - a list of arguments, no shell
            [
                *(str(find_program(tools.ffmpeg)), "-hide_banner", "-v", "error", "-y"),
                *("-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}"),
                *("-r", str(rate), "-i", "pipe:0"),
                *("-ss", f"{sound_start_ms / 1000:.3f}", "-i", str(sound)),
                *("-map", "0:v:0", "-map", "1:a:0", "-shortest"),
                *("-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality)),
                *("-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k"),
                *("-movflags", "+faststart", "-f", "mp4", str(output)),
            ],
            stdin=subprocess.PIPE,
            stderr=messages,
            creationflags=NO_WINDOW,
        )
        assert process.stdin is not None  # noqa: S101
        stream = process.stdin

        def add(picture: Picture) -> None:
            try:
                stream.write(picture.tobytes())
            except OSError as error:
                # On Windows, a pipe whose reader has ended gives another error.
                raise BrokenPipeError from error

        try:
            yield add
            stream.close()
            process.wait()
        except BrokenPipeError:
            process.wait()
        finally:
            kill_process_tree(process.pid)
        if process.returncode != 0:
            messages.seek(0)
            text = messages.read().decode("utf-8", "replace").strip()
            raise EngineError("ffmpeg_failed", f"The video could not be written: {text[-300:]}")
