"""Finds out what a video file really is, and refuses files we cannot use.

The file name proves nothing. A text file can be called talk.mp4.
"""

import itertools
import statistics
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import SAFE_INPUT, Tools, ffmpeg, ffprobe

MIN_DURATION_MS = 1_000

# Common frame rates. Files often store them slightly wrong, such as 29.9998.
STANDARD_RATES = (
    Fraction(24000, 1001),
    Fraction(24),
    Fraction(25),
    Fraction(30000, 1001),
    Fraction(30),
    Fraction(50),
    Fraction(60000, 1001),
    Fraction(60),
)


@dataclass(frozen=True, slots=True)
class VideoFacts:
    """Everything later stages need to know about a source video."""

    container: str
    size_bytes: int
    duration_ms: int
    # As shown on screen, after a phone's rotation note is applied.
    width: int
    height: int
    frame_rate: Fraction
    # True when the time between frames changes. Such videos get a steady copy.
    variable_frame_rate: bool
    video_codec: str
    audio_codec: str
    audio_channels: int
    # Which streams to use. A file can hold several, for example a cover picture.
    video_stream: int
    audio_stream: int
    color_transfer: str


def inspect_video(tools: Tools, path: Path) -> VideoFacts:
    """Read a file's facts, or raise a EngineError that says why it cannot be used."""
    if not path.is_file() or path.stat().st_size == 0:
        raise EngineError("empty_file", "This file is empty.")

    try:
        answer = ffprobe(tools, path, ["-show_format", "-show_streams"], timeout=60)
    except EngineError as error:
        if error.code != "unreadable":
            raise
        raise _explain_unreadable(path) from error

    streams: list[dict[str, Any]] = answer.get("streams", [])
    # A music file's cover art is also a "video" stream. It is a single picture.
    video = _choose(streams, "video", lambda s: not s["disposition"].get("attached_pic"))
    if video is None:
        raise EngineError("no_picture", "This file has sound but no video.")
    audio = _choose(streams, "audio", lambda _: True)
    if audio is None:
        raise EngineError(
            "no_sound", "This video has no sound. ClipForge finds clips by listening to speech."
        )

    _check_that_it_plays(tools, path)
    duration_ms = _duration(tools, path, answer.get("format", {}), video)
    if duration_ms < MIN_DURATION_MS:
        raise EngineError("too_short", "This video is shorter than one second.")

    _check_that_it_is_complete(tools, path, duration_ms)

    width, height = int(video["width"]), int(video["height"])
    if _rotation(video) % 180 == 90:
        width, height = height, width
    frame_rate, variable = _frame_rate(tools, path, video, duration_ms)
    return VideoFacts(
        container=str(answer["format"]["format_name"]).split(",")[0],
        size_bytes=path.stat().st_size,
        duration_ms=duration_ms,
        width=width,
        height=height,
        frame_rate=frame_rate,
        variable_frame_rate=variable,
        video_codec=str(video.get("codec_name", "unknown")),
        audio_codec=str(audio.get("codec_name", "unknown")),
        audio_channels=int(audio.get("channels", 0)),
        video_stream=int(video["index"]),
        audio_stream=int(audio["index"]),
        color_transfer=str(video.get("color_transfer", "")),
    )


def _choose(streams: list[dict[str, Any]], kind: str, accept: Any) -> dict[str, Any] | None:
    """The stream a player would pick: the one marked as default, else the first."""
    fitting = [s for s in streams if s.get("codec_type") == kind and accept(s)]
    marked = [s for s in fitting if s["disposition"].get("default")]
    return next(iter(marked or fitting), None)


def _explain_unreadable(path: Path) -> EngineError:
    """Tell a broken video apart from a file that never was one."""
    with path.open("rb") as file:
        start = file.read(512)
    known_starts = (
        start[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide"),  # MP4, MOV
        start.startswith(b"\x1a\x45\xdf\xa3"),  # MKV, WebM
        start.startswith(b"RIFF") and start[8:12] == b"AVI ",
        start.startswith(b"\x30\x26\xb2\x75"),  # WMV
        start.startswith(b"FLV"),
        start.startswith(b"\x00\x00\x01\xba"),  # MPEG
        start[:1] == b"\x47" and start[188:189] == b"\x47",  # Transport stream
    )
    if any(known_starts):
        return EngineError(
            "damaged_file",
            "This video is damaged or incomplete. Copy, download or export it again.",
        )
    return EngineError("not_a_video", "This is not a video file, whatever its name says.")


def _check_that_it_plays(tools: Tools, path: Path) -> None:
    """Decode the first second. Headers can look fine while the content is broken."""
    try:
        ffmpeg(tools, [*SAFE_INPUT, "-xerror", "-t", "1", "-i", str(path), "-f", "null", "-"])
    except EngineError as error:
        if error.code == "ffmpeg_missing":
            raise
        raise EngineError(
            "damaged_file", "The beginning of this video cannot be played. The file is damaged."
        ) from error


def _check_that_it_is_complete(tools: Tools, path: Path, duration_ms: int) -> None:
    """Look for content near the end. An interrupted copy keeps its promised length."""
    end = duration_ms / 1000
    wanted = max(0.0, end - 5)
    answer = ffprobe(
        tools,
        path,
        ["-read_intervals", f"{wanted:.3f}%", "-show_entries", "packet=pts_time"],
        timeout=120,
    )
    times = [float(p["pts_time"]) for p in answer.get("packets", []) if "pts_time" in p]
    allowed_gap = min(5.0, max(1.0, end * 0.25))
    if not times or max(times) < end - allowed_gap:
        raise EngineError(
            "damaged_file", "The end of this video is missing. Copy, download or export it again."
        )


def _duration(tools: Tools, path: Path, container: dict[str, Any], video: dict[str, Any]) -> int:
    for source in (container, video):
        try:
            return round(float(source["duration"]) * 1000)
        except (KeyError, ValueError):
            continue
    # Recordings made in a browser often lack a length. Walk through the file
    # without decoding it, which is fast.
    copy = ["-map", f"0:{video['index']}", "-c", "copy", "-f", "null", "-"]
    return ffmpeg(tools, [*SAFE_INPUT, "-i", str(path), *copy])


def _rotation(video: dict[str, Any]) -> int:
    for data in video.get("side_data_list", []):
        if "rotation" in data:
            return int(data["rotation"])
    return 0


def _frame_rate(
    tools: Tools, path: Path, video: dict[str, Any], duration_ms: int
) -> tuple[Fraction, bool]:
    """The frame rate, and whether it changes during the video."""
    gaps = _frame_gaps(tools, path, int(video["index"]), duration_ms)
    average = _fraction(video.get("avg_frame_rate"))
    if not gaps:
        return nearest_standard(average or Fraction(30)), False
    typical = statistics.median(gaps)
    # WebM rounds times to a millisecond, so 30 frames a second arrive as gaps of
    # 33, 33 and 34. Only their average shows the true rate.
    normal = statistics.fmean(gap for gap in gaps if _is_normal(gap, typical))
    measured = Fraction(1 / normal).limit_denominator(100_000)
    variable = is_variable(gaps) or (
        # Long still parts can lie between the samples. They pull the average down.
        average is not None and abs(float(average) * normal - 1) > 0.03
    )
    if variable:
        # An uneven video gives a less exact average, so allow a larger error.
        return nearest_standard(measured, tolerance=Fraction(1, 50)), True
    return nearest_standard(average or measured), False


def is_variable(gaps: list[float]) -> bool:
    """Decide from the times between neighbouring frames, in seconds.

    Some formats round times to a millisecond, so 33, 33, 34 is steady. A single
    lost frame is also normal. More than 2% clearly different gaps are not.
    """
    typical = statistics.median(gaps)
    different = sum(not _is_normal(gap, typical) for gap in gaps)
    return different / len(gaps) > 0.02


def _is_normal(gap: float, typical: float) -> bool:
    return abs(gap - typical) <= max(0.002, typical * 0.25)


def _frame_gaps(tools: Tools, path: Path, stream: int, duration_ms: int) -> list[float]:
    """Times between frames, from three samples: start, middle and end."""
    seconds = duration_ms / 1000
    length = 10.0
    starts = {0.0, max(0.0, seconds / 2 - length / 2), max(0.0, seconds - length)}
    gaps: list[float] = []
    for start in sorted(starts):
        answer = ffprobe(
            tools,
            path,
            [
                *("-select_streams", str(stream)),
                *("-read_intervals", f"{start:.3f}%+{length:.0f}"),
                *("-show_entries", "packet=pts_time"),
            ],
            timeout=120,
        )
        times = sorted(float(p["pts_time"]) for p in answer.get("packets", []) if "pts_time" in p)
        gaps += [b - a for a, b in itertools.pairwise(times) if b > a]
    return gaps


def _fraction(text: Any) -> Fraction | None:
    try:
        value = Fraction(str(text))
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def nearest_standard(rate: Fraction, tolerance: Fraction = Fraction(1, 500)) -> Fraction:
    """Correct small errors, and keep unusual rates such as 15 as they are."""
    best = min(STANDARD_RATES, key=lambda standard: abs(standard - rate))
    if abs(best - rate) / best < tolerance:
        return best
    return rate.limit_denominator(1001)
