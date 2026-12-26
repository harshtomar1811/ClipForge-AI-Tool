"""Fetches one YouTube video from a pasted link.

Only for videos you own or may use. It uses no account and no cookies, and it does
not get around a sign-in, a payment or copy protection.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools

logger = logging.getLogger(__name__)

HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


@dataclass(frozen=True, slots=True)
class Download:
    path: Path
    title: str


def find_video_id(link: str) -> str:
    """Read the video ID from a link, or explain why there is none.

    Only this ID is used afterwards. The app builds the address itself, so a link
    can never lead it to another website or into your home network.
    """
    text = link.strip()
    if "://" not in text:
        text = f"https://{text}"
    try:
        address = urlsplit(text)
        host = (address.hostname or "").lower()
    except ValueError:
        host = ""
    if host not in HOSTS or address.scheme not in ("http", "https"):
        raise EngineError("not_youtube", "Paste a link that starts with https://www.youtube.com/")

    parts = [part for part in address.path.split("/") if part]
    query = parse_qs(address.query)
    candidate = ""
    if host == "youtu.be":
        candidate = parts[0] if parts else ""
    elif parts[:1] == ["watch"]:
        candidate = query.get("v", [""])[0]
    elif len(parts) == 2 and parts[0] in ("shorts", "live", "embed"):
        candidate = parts[1]
    if _VIDEO_ID.fullmatch(candidate):
        return candidate

    if parts[:1] == ["playlist"] or "list" in query:
        raise EngineError("playlist_link", "This link is a playlist. Paste the link of one video.")
    if parts and (parts[0].startswith("@") or parts[0] in ("channel", "c", "user")):
        raise EngineError("channel_link", "This link is a channel. Paste the link of one video.")
    raise EngineError("no_video_in_link", "There is no video in this link. Copy it again.")


def video_address(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def download_video(
    tools: Tools,
    video_id: str,
    folder: Path,
    *,
    max_height: int,
    max_bytes: int,
    on_progress: Callable[[float, str], None],
) -> Download:
    """Download one video into an empty folder."""
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import YoutubeDLError

    folder.mkdir(parents=True, exist_ok=True)
    report = _ProgressReport(on_progress)
    options: dict[str, Any] = {
        # The best picture up to the chosen height, plus the best sound.
        "format": f"bv*[height<={max_height}]+ba/b[height<={max_height}]/bv*+ba/b",
        # Same quality in a widely supported format? Then prefer that one.
        "format_sort": [f"res:{max_height}", "fps", "vcodec:h264", "acodec:aac"],
        "merge_output_format": "mp4/mkv",
        "outtmpl": {"default": str(folder / "video.%(ext)s")},
        "ffmpeg_location": None if tools.ffmpeg == "ffmpeg" else tools.ffmpeg,
        "progress_hooks": [report.update],
        # One video, from YouTube, and nothing else.
        "noplaylist": True,
        "allowed_extractors": ["youtube"],
        "max_filesize": max_bytes,
        "cachedir": False,
        "quiet": True,
        "noprogress": True,
        "no_warnings": False,
        "logger": logging.getLogger("yt_dlp"),
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 20,
    }
    try:
        with YoutubeDL(options) as downloader:
            # Look first, download second. The answer includes the reason when a
            # video cannot be fetched at all.
            info = downloader.extract_info(video_address(video_id), download=False)
            _refuse_unfit(info, max_bytes)
            downloader.process_ie_result(info, download=True)
    except YoutubeDLError as error:
        raise explain_failure(str(error)) from error

    files = [path for path in folder.iterdir() if path.suffix in (".mp4", ".mkv", ".webm")]
    if len(files) != 1:
        raise EngineError(
            "video_too_large", "YouTube sent no complete file. It may be larger than your limit."
        )
    return Download(files[0], str(info.get("title") or "YouTube video")[:200])


def _refuse_unfit(info: dict[str, Any], max_bytes: int) -> None:
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise EngineError(
            "live_video", "This stream is not finished yet. Try again when it is over."
        )
    size = info.get("filesize") or info.get("filesize_approx") or 0
    if size > max_bytes:
        raise EngineError(
            "video_too_large",
            f"This video is about {size / 1024**3:.1f} GB, more than your limit. "
            "Choose a lower quality.",
        )


def explain_failure(text: str) -> EngineError:
    """Turn a yt-dlp message into one a person can act on."""
    # The message begins with the video's ID, which can contain any letters.
    lower = re.sub(r"\[youtube[^\]]*\] [\w-]{11}: ", "", text).lower()
    reasons = (
        (
            ("private video", "members-only", "join this channel"),
            EngineError("video_private", "This video is private or for members only."),
        ),
        (
            ("sign in", "login required", "not a bot", "age-restricted"),
            EngineError(
                "sign_in_needed",
                "YouTube wants a sign-in for this video, and ClipForge never signs in. "
                "If it is your video, upload the file instead.",
            ),
        ),
        (
            ("video unavailable", "has been removed", "no longer available", "terminated"),
            EngineError("video_unavailable", "This video does not exist or was removed."),
        ),
        (
            ("in your country", "geo restriction", "geo-restrict"),
            EngineError("video_blocked", "This video is blocked in your country."),
        ),
        (
            ("drm protected", "drm-protected", "drm protection"),
            EngineError("video_protected", "This video is copy-protected and cannot be used."),
        ),
        (
            ("no space left",),
            EngineError("disk_full", "The disk is full. Free some space, then try again."),
        ),
        (
            (
                "timed out",
                "connection",
                "getaddrinfo",
                "name resolution",
                "temporary",
                "http error 5",
            ),
            EngineError(
                "network_problem", "YouTube did not answer. Check your internet.", retryable=True
            ),
        ),
    )
    for words, reason in reasons:
        if any(word in lower for word in words):
            return reason
    return EngineError(
        "download_failed",
        "The download failed. YouTube changes often, so update the downloader with "
        f".\\clipforge update-links and try again. ({text[:200]})",
    )


class _ProgressReport:
    """Turns yt-dlp's reports into one number that only grows.

    Picture and sound arrive as two downloads, each going from 0 to 100%. The
    picture is nearly all of the data, so it gets most of the bar.
    """

    def __init__(self, on_progress: Callable[[float, str], None]) -> None:
        self._on_progress = on_progress
        self._finished = 0
        self._best = 0.0

    def update(self, event: dict[str, Any]) -> None:
        if event.get("status") == "finished":
            self._finished += 1
            return
        total = event.get("total_bytes") or event.get("total_bytes_estimate")
        done = event.get("downloaded_bytes")
        if not total or done is None:
            return
        part = min(done / total, 1.0)
        fraction = part * 0.85 if self._finished == 0 else 0.85 + part * 0.1
        self._best = max(self._best, fraction)
        what = "picture" if self._finished == 0 else "sound"
        self._on_progress(self._best, f"Downloading {what}, {done / 1024**2:.0f} MB so far")
