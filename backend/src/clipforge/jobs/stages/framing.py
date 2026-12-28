"""The stages that turn a wide picture into a vertical one.

    shots         preview.mp4 -> shots.json       every camera cut of the video
    framing       clip        -> framing.json     faces, who speaks, and the windows
    check_video   framing     -> check.mp4        what ClipForge saw and decided

The heavy libraries are imported inside the functions. The API also reads the list of
stages, and it must start quickly.
"""

import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.types import RunReport, Span
from clipforge.engines.vision.types import FramingFile, Part, Voice
from clipforge.jobs.stages.base import Stage, StageContext
from clipforge.schemas.media import AssetResult
from clipforge.storage.files import move_into_place


class FilmFacts(BaseModel):
    """What a stage must know about a video file."""

    model_config = ConfigDict(frozen=True)

    path: str
    width: int
    height: int
    rate_num: int
    rate_den: int

    @property
    def rate(self) -> Fraction:
        return Fraction(self.rate_num, self.rate_den)


class CutData(BaseModel):
    time_ms: int
    score: float


class ShotsFile(BaseModel):
    duration_ms: int
    cuts: list[CutData]


def _film(facts: FilmFacts, context: StageContext) -> Any:
    from clipforge.engines.vision.frames import Film

    return Film(context.storage.absolute(facts.path), facts.width, facts.height, facts.rate)


def _save(output: Path, text: str, context: StageContext) -> dict[str, Any]:
    temporary = context.temporary_dir / output.name
    temporary.write_text(text, encoding="utf-8")
    size = temporary.stat().st_size
    output.parent.mkdir(parents=True, exist_ok=True)
    move_into_place(temporary, output)
    return AssetResult(path=context.storage.relative(output), size_bytes=size).model_dump()


def make_shots(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    from clipforge.engines.vision.shots import find_cuts

    facts = FilmFacts.model_validate(params["film"])
    cuts = find_cuts(
        Tools.from_settings(context.settings),
        _film(facts, context),
        end_ms=params["duration_ms"],
        on_progress=lambda f: context.progress(f, "Looking for camera cuts"),
    )
    made = ShotsFile(
        duration_ms=params["duration_ms"],
        cuts=[CutData(time_ms=cut.time_ms, score=cut.score) for cut in cuts],
    )
    output = context.storage.absolute(params["output"])
    return _save(output, made.model_dump_json(), context)


def make_framing(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    """Plan the vertical frame of one clip."""
    import torch

    from clipforge.engines.speech import gpu, voice
    from clipforge.engines.vision import framing
    from clipforge.engines.vision.faces import YuNet
    from clipforge.engines.vision.shots import find_cuts, refine_cut
    from clipforge.engines.vision.talking import MODEL_NAME, LrAsd

    started = time.monotonic()
    tools = Tools.from_settings(context.settings)
    span = Span(start_ms=params["start_ms"], end_ms=params["end_ms"])
    preview = FilmFacts.model_validate(params["preview"])
    source = FilmFacts.model_validate(params["source"])
    film = _film(preview, context)
    voices = [Voice.model_validate(voice) for voice in params["voices"]]

    context.progress(0.0, "Looking for camera cuts")
    cuts = params["cuts"]
    if cuts is None:
        # A project from before ClipForge knew about cuts.
        found = find_cuts(tools, film, start_ms=span.start_ms, end_ms=span.end_ms)
        cuts = [cut.time_ms for cut in found]
    if source.rate > preview.rate:
        cuts = [refine_cut(tools, _film(source, context), cut) for cut in cuts]

    seen = framing.find_people(
        tools,
        film,
        YuNet(),
        cuts,
        start_ms=span.start_ms,
        end_ms=span.end_ms,
        on_progress=lambda f: context.progress(0.05 + 0.35 * f, "Looking for faces"),
    )

    outcome = gpu.Outcome(device="Processor")
    if seen.tracks:
        sound = voice.read_sound(context.storage.absolute(params["sound"]))

        def work(attempt: gpu.Attempt) -> None:
            framing.hear_people(
                tools,
                film,
                LrAsd(attempt),
                seen,
                sound,
                start_ms=span.start_ms,
                end_ms=span.end_ms,
                on_progress=lambda f: context.progress(0.4 + 0.58 * f, "Finding out who speaks"),
            )

        attempts = gpu.plan_attempts(
            context.settings.ai_device, gpu_works=torch.cuda.is_available(), batch_size=16
        )
        _, outcome = gpu.run_with_fallback(attempts, work)

    context.progress(0.99, "Placing the window")
    parts, voice_of = framing.make_parts(
        seen, voices, film, source.height, start_ms=span.start_ms, end_ms=span.end_ms
    )
    made = FramingFile(
        start_ms=span.start_ms,
        end_ms=span.end_ms,
        width=source.width,
        height=source.height,
        shots=seen.shots,
        tracks=[framing.as_data(track) for track in seen.tracks],
        people=seen.people,
        voice_of=voice_of,
        parts=parts,
        run=RunReport(
            model=MODEL_NAME,
            device=outcome.device,
            seconds=round(time.monotonic() - started, 1),
            gpu_memory_mb=outcome.gpu_memory_mb,
            notes=outcome.notes,
        ),
    )
    return _save(context.storage.absolute(params["output"]), made.model_dump_json(), context)


def make_check_video(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    from clipforge.engines.vision.check_video import make_check_video as draw

    text = context.storage.absolute(params["framing"]).read_text(encoding="utf-8")
    output = context.storage.absolute(params["output"])
    temporary = context.temporary_dir / output.name
    draw(
        Tools.from_settings(context.settings),
        _film(FilmFacts.model_validate(params["preview"]), context),
        FramingFile.model_validate_json(text),
        [Part.model_validate(part) for part in params["parts"]],
        params["names"],
        temporary,
        lambda f: context.progress(f, "Drawing the check video"),
    )
    size = temporary.stat().st_size
    move_into_place(temporary, output)
    return AssetResult(path=context.storage.relative(output), size_bytes=size).model_dump()


STAGES = (
    Stage("shots", make_shots),
    Stage("framing", make_framing),
    Stage("check_video", make_check_video),
)
