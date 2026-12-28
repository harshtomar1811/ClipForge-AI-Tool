"""What a render needs to know, and what it reports."""

from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from pathlib import Path


@dataclass(frozen=True, slots=True)
class SourceVideo:
    """The original video, or its steady copy."""

    path: Path
    width: int
    height: int
    rate: Fraction
    video_stream: int
    audio_stream: int
    colours: "Colours"


@dataclass(frozen=True, slots=True)
class Colours:
    """How the numbers in a video become colours. Videos differ in this."""

    # "bt601" for old small videos, "bt709" for HD, "bt2020" for HDR.
    matrix: str = "bt709"
    # Phones and screen recorders sometimes use all 256 values ("pc") and not 16 to 235.
    is_full_range: bool = False
    # Brighter than a normal screen can show: "pq", "hlg", or nothing.
    hdr: str | None = None


class Quality(StrEnum):
    # The graphics card if it can encode. Much faster.
    FAST = "fast"
    # The processor. A little better for the same file size.
    BEST = "best"


@dataclass(frozen=True, slots=True)
class Size:
    width: int
    height: int


FULL_HD = Size(1080, 1920)
ULTRA_HD = Size(2160, 3840)


@dataclass(frozen=True, slots=True)
class Rendered:
    """Measured in the finished file, not only planned."""

    pictures: int
    duration_ms: int
    size_bytes: int
    encoder: str
    seconds: float
    # Loudness before and after, in LUFS. None: the clip is silent, or was not changed.
    loudness_before: float | None
    loudness_after: float | None
    notes: tuple[str, ...]
