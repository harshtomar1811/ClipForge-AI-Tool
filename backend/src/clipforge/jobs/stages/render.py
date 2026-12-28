"""The stage that makes a finished clip.

render      original video + edit plan -> exports/<render id>.mp4
"""

from fractions import Fraction
from typing import Any

from pydantic import BaseModel

from clipforge.engines.edit.types import EditPlan
from clipforge.engines.media.tools import Tools
from clipforge.engines.render.types import Quality, Rendered, Size, SourceVideo
from clipforge.jobs.stages.base import Stage, StageContext
from clipforge.storage.files import move_into_place


class RenderTask(BaseModel):
    """Everything about one export. The stage needs no database."""

    clip_id: str
    render_id: str
    # The original video, or its steady copy.
    source: str
    source_width: int
    source_height: int
    video_stream: int
    audio_stream: int
    # How many pictures a second the finished clip gets.
    rate_num: int
    rate_den: int
    width: int
    height: int
    quality: Quality
    plan: EditPlan
    output: str


class RenderResult(BaseModel):
    path: str
    size_bytes: int
    duration_ms: int
    report: "RenderReport"


class RenderReport(BaseModel):
    """How the file was made. Shown on the page."""

    pictures: int
    encoder: str
    seconds: float
    loudness_before: float | None = None
    loudness_after: float | None = None
    notes: list[str] = []

    @classmethod
    def of(cls, made: Rendered) -> "RenderReport":
        return cls(
            pictures=made.pictures,
            encoder=made.encoder,
            seconds=made.seconds,
            loudness_before=made.loudness_before,
            loudness_after=made.loudness_after,
            notes=list(made.notes),
        )


def open_source(task: RenderTask, tools: Tools, context: StageContext) -> SourceVideo:
    from clipforge.engines.render.video import read_colours

    path = context.storage.absolute(task.source)
    return SourceVideo(
        path=path,
        width=task.source_width,
        height=task.source_height,
        rate=Fraction(task.rate_num, task.rate_den),
        video_stream=task.video_stream,
        audio_stream=task.audio_stream,
        colours=read_colours(tools, path, task.video_stream, task.source_height),
    )


def render(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    from clipforge.engines.render.video import Render

    task = RenderTask.model_validate(params)
    tools = Tools.from_settings(context.settings)
    work = Render(
        tools,
        task.plan,
        open_source(task, tools, context),
        Size(task.width, task.height),
        context.temporary_dir,
    )
    # A half-finished video stays in the temporary folder, and that is deleted.
    temporary = context.temporary_dir / "finished.mp4"
    made = work.write(temporary, task.quality, context.progress)
    output = context.storage.absolute(task.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    move_into_place(temporary, output)
    return RenderResult(
        path=task.output,
        size_bytes=made.size_bytes,
        duration_ms=made.duration_ms,
        report=RenderReport.of(made),
    ).model_dump(mode="json")


STAGES = (Stage("render", render),)
