"""Turns an inspected video into the facts we store."""

from pathlib import Path
from typing import Any

from clipforge.engines.media.inspect import VideoFacts
from clipforge.schemas.media import AssetResult
from clipforge.storage.files import Storage


def describe_video(
    storage: Storage, path: Path, facts: VideoFacts, *, sha256: str | None = None, **extra: Any
) -> AssetResult:
    return AssetResult(
        path=storage.relative(path),
        size_bytes=facts.size_bytes,
        sha256=sha256,
        duration_ms=facts.duration_ms,
        width=facts.width,
        height=facts.height,
        frame_rate_num=facts.frame_rate.numerator,
        frame_rate_den=facts.frame_rate.denominator,
        details={
            "container": facts.container,
            "video_codec": facts.video_codec,
            "audio_codec": facts.audio_codec,
            "audio_channels": facts.audio_channels,
            "video_stream": facts.video_stream,
            "audio_stream": facts.audio_stream,
            "color_transfer": facts.color_transfer,
            "variable_frame_rate": facts.variable_frame_rate,
            **extra,
        },
    )
