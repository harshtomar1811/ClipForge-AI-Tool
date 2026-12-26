"""Receives a video file from the browser.

The file goes straight from the network to the disk in small pieces, so a 10 GB
video needs no more memory than a short one.
"""

import asyncio
import hashlib
import logging
import shutil
from collections.abc import AsyncIterator
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path, PurePath

from clipforge.core.config import Settings
from clipforge.core.errors import AppError
from clipforge.engines.errors import EngineError
from clipforge.engines.media.inspect import VideoFacts, inspect_video
from clipforge.engines.media.tools import Tools
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

# Checked again by looking inside the file. This list only gives a quick, friendly
# answer for obvious mistakes such as a PDF.
EXTENSIONS = (
    *(".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"),
    *(".mpg", ".mpeg", ".ts", ".mts", ".m2ts", ".wmv", ".flv", ".3gp"),
)
PIECE_BYTES = 4 * 1024 * 1024


class UploadTooLargeError(AppError):
    status = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    code = "file_too_large"


class DiskFullError(AppError):
    status = HTTPStatus.INSUFFICIENT_STORAGE
    code = "disk_full"


class UnusableVideoError(AppError):
    """The file arrived, but it is not a video we can work with."""

    status = HTTPStatus.UNPROCESSABLE_ENTITY

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Upload:
    path: Path
    sha256: str
    facts: VideoFacts


def check_before_upload(settings: Settings, file_name: str, size: int | None) -> None:
    """Refuse early, before gigabytes have been sent."""
    extension = PurePath(file_name).suffix.lower()
    if extension not in EXTENSIONS:
        raise UnusableVideoError(
            "unknown_file_type",
            f"{extension or 'This file type'} is not supported. Use MP4 or MOV.",
        )
    if size is not None:
        check_size(settings, size)
        check_disk_space(settings, size)


def check_size(settings: Settings, size: int) -> None:
    if size > settings.max_upload_bytes:
        raise UploadTooLargeError(
            f"This file is larger than {settings.max_upload_gb} GB. "
            "Raise CLIPFORGE_MAX_UPLOAD_GB in .env to allow more."
        )


def available_bytes(settings: Settings) -> int:
    """Free disk space, without the part that must always stay free."""
    return max(0, shutil.disk_usage(settings.data_dir).free - settings.min_free_disk_bytes)


def check_disk_space(settings: Settings, size: int = 1) -> None:
    if size > available_bytes(settings):
        raise DiskFullError(
            f"There is not enough disk space. ClipForge keeps {settings.min_free_disk_gb} GB free."
        )


async def receive(settings: Settings, pieces: AsyncIterator[bytes]) -> Upload:
    """Save an upload, fingerprint it on the way, and check that it is a video."""
    path = Storage(settings.data_dir).new_upload_path()
    try:
        sha256 = await _write(settings, path, pieces)
        facts = await asyncio.to_thread(inspect_video, Tools.from_settings(settings), path)
    except EngineError as error:
        path.unlink(missing_ok=True)
        raise UnusableVideoError(error.code, error.message) from error
    except BaseException:
        # Also when the browser goes away in the middle, which cancels this task.
        path.unlink(missing_ok=True)
        raise
    return Upload(path, sha256, facts)


async def _write(settings: Settings, path: Path, pieces: AsyncIterator[bytes]) -> str:
    fingerprint = hashlib.sha256()
    waiting = bytearray()
    total = 0
    with path.open("wb") as file:

        def save(data: bytes) -> None:
            file.write(data)
            fingerprint.update(data)

        # Network pieces are only 64 KB. Collecting 4 MB and saving it in another
        # thread keeps the API free to answer other requests.
        async for piece in pieces:
            waiting += piece
            total += len(piece)
            if len(waiting) >= PIECE_BYTES:
                check_size(settings, total)
                await asyncio.to_thread(save, bytes(waiting))
                waiting.clear()
        await asyncio.to_thread(save, bytes(waiting))
    return fingerprint.hexdigest()
