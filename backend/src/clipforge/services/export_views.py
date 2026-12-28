"""Turns edits and exports into the shapes of the API."""

from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db.models import CaptionTemplate, Clip, JobStatus, Render
from clipforge.engines.edit.captions import make_captions
from clipforge.engines.edit.styles import BUILT_IN, CaptionStyle
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import EditChoices, EditPlan
from clipforge.engines.render.types import FULL_HD, ULTRA_HD, Quality
from clipforge.jobs.stages.render import RenderReport
from clipforge.schemas.export import (
    ClipEdit,
    CutRead,
    PlanRead,
    RenderRead,
    SizeOption,
    TemplateRead,
    VersionRead,
)
from clipforge.services import editing
from clipforge.services.renders import enlargement


def read_plan(plan: EditPlan, source: editing.Source) -> PlanRead:
    time = TimeMap(plan, (cut for cut in plan.cuts if cut.is_on), source.rate)
    return PlanRead(
        length_ms=round(time.length_ms),
        original_ms=plan.length_ms,
        cuts=[
            CutRead(
                key=cut.key,
                kind=cut.kind,
                start_ms=cut.start_ms,
                end_ms=cut.end_ms,
                text=cut.text,
                is_on=cut.is_on,
                is_rough=cut.is_rough,
            )
            for cut in plan.cuts
        ],
        caption_lines=len(make_captions(plan, time)),
        zooms=len(plan.zooms),
    )


def try_choices(session: Session, settings: Settings, clip: Clip, choices: EditChoices) -> PlanRead:
    """What these choices would give. Nothing is saved."""
    source = editing.find_source(settings, clip)
    return read_plan(editing.build_plan(session, settings, clip, choices), source)


def read_clip_edit(session: Session, settings: Settings, clip: Clip) -> ClipEdit:
    source = editing.find_source(settings, clip)
    choices = editing.current_choices(session, clip)
    return ClipEdit(
        id=clip.id,
        project_id=clip.project_id,
        title=clip.title,
        start_ms=clip.start_ms,
        end_ms=clip.end_ms,
        is_framed=clip.framing is not None,
        choices=choices,
        plan=try_choices(session, settings, clip, choices) if clip.framing else None,
        versions=[
            VersionRead(number=version.number, created_at=version.created_at)
            for version in reversed(clip.versions)
        ],
        sizes=[
            SizeOption(
                height=1920 if size == FULL_HD else 3840,
                width=size.width,
                enlarged=round(enlargement(source.width, source.height, size), 2),
            )
            for size in (FULL_HD, ULTRA_HD)
        ],
        frame_rate=round(float(source.rate), 3),
        renders=[read_render(render) for render in clip.renders],
    )


def read_render(render: Render) -> RenderRead:
    job = render.job
    if render.path is not None:
        status, progress, message = JobStatus.COMPLETED, 1.0, "Finished"
    elif job is not None:
        status, progress, message = JobStatus(job.status), job.progress, job.message
    else:
        status, progress, message = JobStatus.FAILED, 0.0, "The work on this export was removed."
    return RenderRead(
        id=render.id,
        clip_id=render.clip_id,
        project_id=render.clip.project_id,
        title=render.clip.title,
        version=render.version.number,
        width=render.width,
        height=render.height,
        frame_rate=round(float(render.frame_rate), 3),
        quality=Quality(render.quality),
        status=status,
        progress=progress,
        message=message,
        error_message=job.error_message if job is not None and render.path is None else None,
        job_id=render.job_id,
        size_bytes=render.size_bytes,
        duration_ms=render.duration_ms,
        report=RenderReport.model_validate(render.report) if render.report else None,
        created_at=render.created_at,
        finished_at=render.finished_at,
    )


def read_template(template: CaptionTemplate) -> TemplateRead:
    return TemplateRead(
        id=str(template.id),
        name=template.name,
        is_built_in=False,
        style=CaptionStyle.model_validate(template.style),
    )


def read_templates(session: Session) -> list[TemplateRead]:
    built_in = [
        TemplateRead(id=key, name=name, is_built_in=True, style=style)
        for key, (name, style) in BUILT_IN.items()
    ]
    return built_in + [read_template(template) for template in editing.list_templates(session)]
