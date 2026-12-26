"""The stages that turn a source video into working files."""

import hashlib
from pathlib import Path
from typing import Any

from clipforge.engines.media import convert
from clipforge.engines.media.inspect import inspect_video
from clipforge.engines.media.tools import Tools
from clipforge.jobs.stages.base import Stage, StageContext
from clipforge.schemas.media import AssetResult, SourceFacts
from clipforge.services.assets import describe_video
from clipforge.storage.files import move_into_place


def _open(params: dict[str, Any], context: StageContext) -> tuple[Tools, Path, Path, SourceFacts]:
    """The parts every conversion needs: programs, input, final place, facts."""
    return (
        Tools.from_settings(context.settings),
        context.storage.absolute(params["input"]),
        context.storage.absolute(params["output"]),
        SourceFacts.model_validate(params["facts"]),
    )


def make_steady(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    tools, source, output, facts = _open(params, context)
    temporary = context.temporary_dir / output.name
    encoder = convert.make_steady_copy(
        tools,
        source,
        temporary,
        video_stream=facts.video_stream,
        audio_stream=facts.audio_stream,
        frame_rate=min(facts.frame_rate, convert.MAX_STEADY_RATE),
        duration_ms=facts.duration_ms,
        on_progress=lambda f: context.progress(f, "Evening out the frame rate"),
    )
    made = inspect_video(tools, temporary)
    move_into_place(temporary, output)
    return describe_video(context.storage, output, made, encoder=encoder).model_dump()


def make_preview(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    tools, source, output, facts = _open(params, context)
    temporary = context.temporary_dir / output.name
    encoder = convert.make_preview(
        tools,
        source,
        temporary,
        video_stream=facts.video_stream,
        audio_stream=facts.audio_stream,
        frame_rate=facts.frame_rate,
        duration_ms=facts.duration_ms,
        on_progress=lambda f: context.progress(f, "Making a small copy for the player"),
    )
    made = inspect_video(tools, temporary)
    move_into_place(temporary, output)
    return describe_video(context.storage, output, made, encoder=encoder).model_dump()


def make_audio(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    tools, source, output, facts = _open(params, context)
    temporary = context.temporary_dir / output.name
    convert.make_audio(
        tools,
        source,
        temporary,
        stream=facts.audio_stream,
        duration_ms=facts.duration_ms,
        on_progress=lambda f: context.progress(f, "Extracting the sound"),
    )
    size = temporary.stat().st_size
    move_into_place(temporary, output)
    return AssetResult(
        path=context.storage.relative(output),
        size_bytes=size,
        # 16,000 samples a second with 2 bytes each make 32 bytes per millisecond.
        duration_ms=size // 32,
        details={"sample_rate": 16000, "channels": 1},
    ).model_dump()


def make_thumbnail(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    tools, source, output, facts = _open(params, context)
    temporary = context.temporary_dir / output.name
    context.progress(0.1, "Choosing a picture")
    convert.make_thumbnail(
        tools, source, temporary, stream=facts.video_stream, duration_ms=facts.duration_ms
    )
    size = temporary.stat().st_size
    move_into_place(temporary, output)
    return AssetResult(path=context.storage.relative(output), size_bytes=size).model_dump()


def fingerprint(path: Path) -> str:
    """The SHA-256 of a file, read in pieces so that memory use stays small."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


STAGES = (
    Stage("steady", make_steady),
    Stage("thumbnail", make_thumbnail),
    Stage("audio", make_audio),
    Stage("preview", make_preview),
)
