"""Chooses the H.264 encoder: the graphics card if it really works, else the CPU."""

import subprocess
import threading
import time

from clipforge.core.processes import ProgramNotFoundError, run_command
from clipforge.engines.media.tools import Tools

GPU_ENCODER = "h264_nvenc"
CPU_ENCODER = "libx264"

_REMEMBER_SECONDS = 600
_memory: dict[tuple[str, str], tuple[float, str | None]] = {}
_lock = threading.Lock()


def find_encoder_problem(tools: Tools, encoder: str) -> str | None:
    """Encode half a second of black vertical video. Returns the error, if any.

    Being listed by FFmpeg proves nothing: an old driver fails only when the
    encoder starts. The answer is remembered for ten minutes.
    """
    key = (tools.ffmpeg, encoder)
    with _lock:
        remembered = _memory.get(key)
        if remembered and time.monotonic() - remembered[0] < _REMEMBER_SECONDS:
            return remembered[1]
        problem = _test(tools, encoder)
        _memory[key] = (time.monotonic(), problem)
        return problem


def forget_encoder_tests() -> None:
    with _lock:
        _memory.clear()


def _test(tools: Tools, encoder: str) -> str | None:
    source = "color=black:size=1080x1920:rate=30:duration=0.5"
    arguments = [
        *("-hide_banner", "-v", "error"),
        *("-f", "lavfi", "-i", source),
        *("-pix_fmt", "yuv420p", "-c:v", encoder),
        *("-f", "null", "-"),
    ]
    try:
        result = run_command(tools.ffmpeg, arguments, timeout=30)
    except subprocess.TimeoutExpired:
        return "the test took longer than 30 seconds"
    except ProgramNotFoundError:
        return "FFmpeg was not found"
    if result.exit_code == 0:
        return None
    lines = [line.strip() for line in result.stderr.splitlines() if line.strip()]
    # "[h264_nvenc @ 0x5624] Cannot load nvcuda.dll" -> "Cannot load nvcuda.dll"
    return lines[0].partition("] ")[2] or lines[0] if lines else f"exit code {result.exit_code}"


def gpu_encoding_works(tools: Tools) -> bool:
    return find_encoder_problem(tools, GPU_ENCODER) is None


def encoder_options(encoder: str, *, quality: int, frame_rate: float) -> list[str]:
    """Options for constant quality. Lower numbers mean better quality.

    A keyframe every second makes jumping in the player quick, because a player
    can only start decoding at a keyframe.
    """
    shared = ["-pix_fmt", "yuv420p", "-g", str(max(1, round(frame_rate)))]
    if encoder == GPU_ENCODER:
        # The two encoders count quality differently. About 4 steps more on the
        # graphics card looks the same as x264.
        rate = ["-rc", "vbr", "-cq", str(quality + 4), "-b:v", "0"]
        return ["-c:v", GPU_ENCODER, "-preset", "p4", *rate, *shared]
    return ["-c:v", CPU_ENCODER, "-preset", "veryfast", "-crf", str(quality), *shared]
