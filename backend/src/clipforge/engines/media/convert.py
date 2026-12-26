"""Makes the working files: steady copy, audio, preview and thumbnail.

Each function reads one file and writes one file. Where the files belong is not
decided here.
"""

import logging
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from clipforge.engines.errors import EngineError
from clipforge.engines.media.encoders import (
    CPU_ENCODER,
    GPU_ENCODER,
    encoder_options,
    gpu_encoding_works,
)
from clipforge.engines.media.tools import SAFE_INPUT, Tools, ffmpeg

logger = logging.getLogger(__name__)

OnProgress = Callable[[float], None]

PREVIEW_SHORT_SIDE = 720
PREVIEW_MAX_RATE = 30
MAX_STEADY_RATE = Fraction(60)

# The order of streams in every file we make ourselves.
OWN_VIDEO_STREAM, OWN_AUDIO_STREAM = 0, 1

# Phones and capture tools sometimes start the sound a little later than the
# picture. `first_pts=0` fills that gap with silence, and `async=1` closes gaps in
# the middle. Second 60 of the sound is then second 60 of the picture.
KEEP_SOUND_IN_STEP = "aresample=async=1:first_pts=0"


def make_audio(
    tools: Tools,
    source: Path,
    output: Path,
    *,
    stream: int,
    duration_ms: int,
    on_progress: OnProgress,
) -> None:
    """One channel at 16,000 samples per second: the format Whisper was trained on."""
    ffmpeg(
        tools,
        [
            *(*SAFE_INPUT, "-i", str(source), "-map", f"0:{stream}"),
            *("-af", KEEP_SOUND_IN_STEP, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"),
            *("-f", "wav", str(output)),
        ],
        duration_ms=duration_ms,
        on_progress=on_progress,
    )


def make_preview(
    tools: Tools,
    source: Path,
    output: Path,
    *,
    video_stream: int,
    audio_stream: int,
    frame_rate: Fraction,
    duration_ms: int,
    on_progress: OnProgress,
) -> str:
    """A small copy for the browser. Never used for an export. Returns the encoder."""
    rate = min(frame_rate, Fraction(PREVIEW_MAX_RATE))
    # Shrink the shorter side to 720 pixels, never enlarge it. -2 picks the other
    # side so that the shape stays and the number is even, which H.264 needs.
    short = PREVIEW_SHORT_SIDE
    scale = (
        f"scale=w='if(gte(iw,ih),-2,trunc(min({short},iw)/2)*2)'"
        f":h='if(gte(iw,ih),trunc(min({short},ih)/2)*2,-2)'"
    )
    return _encode(
        tools,
        source,
        output,
        streams=(video_stream, audio_stream),
        filters=f"fps={rate},{scale},setsar=1",
        frame_rate=rate,
        quality=24,
        sound=["-c:a", "aac", "-b:a", "128k", "-ac", "2"],
        duration_ms=duration_ms,
        on_progress=on_progress,
    )


def make_steady_copy(
    tools: Tools,
    source: Path,
    output: Path,
    *,
    video_stream: int,
    audio_stream: int,
    frame_rate: Fraction,
    duration_ms: int,
    on_progress: OnProgress,
) -> str:
    """A full-size copy with equal time between all frames. Returns the encoder.

    The quality is set very high, because later exports are made from this copy.
    """
    return _encode(
        tools,
        source,
        output,
        streams=(video_stream, audio_stream),
        # Odd sizes occur in screen recordings, and H.264 cannot store them.
        filters=f"fps={frame_rate},scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1",
        frame_rate=frame_rate,
        quality=16,
        sound=["-c:a", "aac", "-b:a", "256k"],
        duration_ms=duration_ms,
        on_progress=on_progress,
    )


def make_thumbnail(
    tools: Tools, source: Path, output: Path, *, stream: int, duration_ms: int
) -> None:
    """A typical picture from the first part of the video, 640 pixels wide."""
    # Not the first frame, which is often black. FFmpeg's thumbnail filter picks
    # the most ordinary frame of a group, so it skips blurred transitions.
    start = min(duration_ms / 1000 * 0.1, 60)
    ffmpeg(
        tools,
        [
            *(*SAFE_INPUT, "-ss", f"{start:.3f}", "-i", str(source), "-map", f"0:{stream}"),
            *("-vf", "thumbnail=60,scale=640:-2,setsar=1", "-frames:v", "1"),
            *("-c:v", "mjpeg", "-pix_fmt", "yuvj420p", "-q:v", "4"),
            *("-f", "image2", "-update", "1", str(output)),
        ],
    )


def _encode(
    tools: Tools,
    source: Path,
    output: Path,
    *,
    streams: tuple[int, int],
    filters: str,
    frame_rate: Fraction,
    quality: int,
    sound: list[str],
    duration_ms: int,
    on_progress: OnProgress,
) -> str:
    def run(encoder: str) -> str:
        video_stream, audio_stream = streams
        ffmpeg(
            tools,
            [
                *(*SAFE_INPUT, "-i", str(source)),
                *("-map", f"0:{video_stream}", "-map", f"0:{audio_stream}"),
                *("-vf", filters),
                *encoder_options(encoder, quality=quality, frame_rate=float(frame_rate)),
                *("-af", KEEP_SOUND_IN_STEP, *sound),
                # Put the index at the front, so the browser can start at once.
                *("-map_metadata", "-1", "-movflags", "+faststart", "-f", "mp4", str(output)),
            ],
            duration_ms=duration_ms,
            on_progress=on_progress,
        )
        return encoder

    if not gpu_encoding_works(tools):
        return run(CPU_ENCODER)
    try:
        return run(GPU_ENCODER)
    except EngineError as error:
        if error.code != "ffmpeg_failed":
            raise
        # Unusual sizes, or no free GPU memory. The CPU can do it as well.
        logger.warning("GPU encoding failed, using the CPU", extra={"reason": error.message})
        return run(CPU_ENCODER)
