"""Runs FFmpeg and ffprobe with safe options."""

import contextlib
import json
import subprocess
import threading
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from clipforge.core.config import Settings
from clipforge.core.processes import (
    NO_WINDOW,
    ProgramNotFoundError,
    find_program,
    kill_process_tree,
    run_command,
)
from clipforge.engines.errors import EngineError

# File types we accept, by FFmpeg's names. Playlist types such as HLS are left out
# on purpose: a small text file could otherwise make FFmpeg open other files or
# web addresses.
CONTAINERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg,asf,flv"
SAFE_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", CONTAINERS)


@dataclass(frozen=True, slots=True)
class Tools:
    """The programs to use. Passed in, so the engines do not read settings."""

    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"

    @classmethod
    def from_settings(cls, settings: Settings) -> "Tools":
        return cls(settings.ffmpeg_path, settings.ffprobe_path)


def _not_found(program: str) -> EngineError:
    return EngineError(
        "ffmpeg_missing",
        f"{program} was not found. The System status page shows how to install it.",
    )


def ffprobe(tools: Tools, path: Path, arguments: Sequence[str], *, timeout: float) -> Any:
    """Ask ffprobe about a file and return its JSON answer."""
    try:
        result = run_command(
            tools.ffprobe,
            ["-v", "error", *SAFE_INPUT, *arguments, "-of", "json", "-i", str(path)],
            timeout=timeout,
        )
    except ProgramNotFoundError as error:
        raise _not_found("ffprobe") from error
    except subprocess.TimeoutExpired as error:
        raise EngineError("damaged_file", "Reading this file took too long.") from error
    if result.exit_code != 0:
        raise EngineError("unreadable", result.stderr.strip()[-300:])
    return json.loads(result.stdout or "{}")


def ffmpeg(
    tools: Tools,
    arguments: Sequence[str],
    *,
    duration_ms: int | None = None,
    on_progress: Callable[[float], None] | None = None,
    folder: Path | None = None,
) -> int:
    """Run FFmpeg to the end. Returns the length of the output in milliseconds.

    FFmpeg reports the time it has reached on its standard output. Divided by the
    known length, that gives the progress. `folder` is where it looks for files that are
    named without a folder.
    """
    try:
        program = str(find_program(tools.ffmpeg))
    except ProgramNotFoundError as error:
        raise _not_found("FFmpeg") from error
    process = subprocess.Popen(  # noqa: S603 - a list of arguments, no shell
        [
            program,
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-nostats",
            "-progress",
            "pipe:1",
            "-y",
            *arguments,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        cwd=folder,
        creationflags=NO_WINDOW,
    )
    assert process.stdout is not None and process.stderr is not None  # noqa: S101
    messages: deque[str] = deque(maxlen=20)
    # Read the messages in a second thread. If nobody reads them, FFmpeg stops as
    # soon as the pipe is full.
    reader = threading.Thread(target=messages.extend, args=(process.stderr,), daemon=True)
    reader.start()

    reached_ms = 0
    try:
        for line in process.stdout:
            name, _, value = line.strip().partition("=")
            if name != "out_time_us":
                continue
            with contextlib.suppress(ValueError):  # "N/A" before the first frame
                reached_ms = max(reached_ms, int(value) // 1000)
                if on_progress and duration_ms:
                    on_progress(min(reached_ms / duration_ms, 1.0))
        exit_code = process.wait()
    finally:
        kill_process_tree(process.pid)
    reader.join(timeout=2)
    if exit_code != 0:
        raise _explain(list(messages))
    return reached_ms


def _explain(messages: list[str]) -> EngineError:
    text = "".join(messages)
    if "No space left on device" in text or "not enough space" in text.lower():
        return EngineError("disk_full", "The disk is full. Free some space, then try again.")
    last = next((line.strip() for line in reversed(messages) if line.strip()), "no message")
    return EngineError("ffmpeg_failed", f"FFmpeg could not finish: {last[:300]}")
