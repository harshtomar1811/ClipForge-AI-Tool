"""What each platform accepts. Checked before you approve a post, not when it is due."""

import re
from dataclasses import dataclass

from clipforge.social.types import PlatformName, Video

_TAG = re.compile(r"#\w+")
_MENTION = re.compile(r"@[\w.]+")
MEGABYTE = 1024 * 1024


@dataclass(frozen=True, slots=True)
class Rules:
    longest_text: int
    longest_title: int = 0
    most_tags: int | None = None
    most_mentions: int | None = None
    shortest_ms: int = 1_000
    longest_ms: int | None = None
    most_bytes: int | None = None
    widest: int | None = None
    slowest_rate: float = 23
    fastest_rate: float = 60


# Read from the official pages on 29 December 2026.
RULES = {
    PlatformName.YOUTUBE: Rules(
        longest_text=5_000,
        longest_title=100,
        # Longer vertical videos are normal videos and not Shorts.
        longest_ms=180_000,
        slowest_rate=1,
    ),
    PlatformName.INSTAGRAM: Rules(
        longest_text=2_200,
        most_tags=30,
        most_mentions=20,
        shortest_ms=3_000,
        longest_ms=15 * 60_000,
        most_bytes=300 * MEGABYTE,
        widest=1_920,
    ),
    PlatformName.TIKTOK: Rules(
        longest_text=2_200,
        longest_ms=10 * 60_000,
        most_bytes=4_096 * MEGABYTE,
        widest=4_096,
    ),
}


def count_letters(platform: PlatformName, text: str) -> int:
    """The length of a text, as the platform counts it."""
    if platform == PlatformName.YOUTUBE:
        # A letter in Hindi counts three times, because YouTube counts bytes here.
        return len(text.encode())
    if platform == PlatformName.TIKTOK:
        return len(text.encode("utf-16-le")) // 2
    return len(text)


def find_text_problems(platform: PlatformName, title: str, text: str) -> list[str]:
    rules, problems = RULES[platform], []
    if rules.longest_title:
        if not title.strip():
            problems.append("The title is missing.")
        if len(title) > rules.longest_title:
            problems.append(f"The title has {len(title)} of {rules.longest_title} letters.")
        if "<" in title + text or ">" in title + text:
            problems.append("YouTube does not allow the signs < and >.")
    length = count_letters(platform, text)
    if length > rules.longest_text:
        problems.append(f"The text is too long: {length:,} of {rules.longest_text:,}.")
    tags, mentions = len(_TAG.findall(text)), len(_MENTION.findall(text))
    if rules.most_tags is not None and tags > rules.most_tags:
        problems.append(f"Too many hashtags: {tags} of {rules.most_tags}.")
    if rules.most_mentions is not None and mentions > rules.most_mentions:
        problems.append(f"Too many names with @: {mentions} of {rules.most_mentions}.")
    return problems


def find_video_problems(platform: PlatformName, video: Video) -> list[str]:
    rules, problems = RULES[platform], []
    if rules.widest is not None and video.width > rules.widest:
        problems.append(
            f"This file is in 4K. {_title(platform)} takes at most {rules.widest:,} pixels in "
            "width. Export the clip in Full HD."
        )
    if video.length_ms < rules.shortest_ms:
        problems.append(f"The clip is shorter than {rules.shortest_ms // 1000} seconds.")
    if rules.longest_ms is not None and video.length_ms > rules.longest_ms:
        minutes = rules.longest_ms // 60_000
        problems.append(f"The clip is longer than {minutes} minutes.")
    if rules.most_bytes is not None and video.size_bytes > rules.most_bytes:
        size, most = video.size_bytes // MEGABYTE, rules.most_bytes // MEGABYTE
        problems.append(f"The file has {size:,} MB. {_title(platform)} takes at most {most:,} MB.")
    if not rules.slowest_rate <= round(video.rate, 2) <= rules.fastest_rate:
        problems.append(
            f"The clip has {video.rate:.0f} pictures a second. {_title(platform)} takes "
            f"{rules.slowest_rate:.0f} to {rules.fastest_rate:.0f}."
        )
    return problems


def _title(platform: PlatformName) -> str:
    return TITLES[platform]


TITLES = {
    PlatformName.YOUTUBE: "YouTube",
    PlatformName.INSTAGRAM: "Instagram",
    PlatformName.TIKTOK: "TikTok",
}
