"""Rules for exports: start them, never make the same file twice, and keep them safe."""

import logging
import tempfile
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, ConflictError, NotFoundError
from clipforge.db.models import Clip, ClipVersion, Job, JobQueue, JobStatus, Render
from clipforge.db.types import utc_now
from clipforge.engines.edit.types import EditChoices, EditPlan
from clipforge.engines.errors import EngineError
from clipforge.engines.media.encoders import gpu_encoding_works
from clipforge.engines.media.tools import Tools
from clipforge.engines.render.types import FULL_HD, ULTRA_HD, Quality, Size, SourceVideo
from clipforge.jobs.stages.render import RenderResult, RenderTask
from clipforge.services import editing
from clipforge.services import jobs as job_service
from clipforge.services.posts import refuse_if_waiting
from clipforge.services.uploads import check_disk_space
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

STAGE = "render"
ACTIVE = (JobStatus.PENDING, JobStatus.PROCESSING)

# Exact pictures are made while you wait. Two at a time leave the computer free enough.
_PICTURES = threading.BoundedSemaphore(2)


@dataclass(frozen=True, slots=True)
class Wish:
    """How the file should be."""

    size: Size = FULL_HD
    quality: Quality = Quality.FAST
    # None: as many pictures a second as the original.
    rate: Fraction | None = None


def enlargement(clip_width: int, clip_height: int, size: Size) -> float:
    """How much the vertical window of this video is enlarged. Above 1, detail is missing."""
    window = min(clip_width, clip_height * 9 / 16)
    return size.width / window


def request_render(
    session: Session, settings: Settings, clip: Clip, version: ClipVersion, wish: Wish
) -> tuple[Render, bool]:
    """Export a version. The same export again gives the file that is already there.

    Returns the export, and whether a new job was made for it.
    """
    source = editing.find_source(settings, clip)
    rate = min(wish.rate or source.rate, source.rate)
    # Asked before anything is written. The first test takes about a second.
    is_gpu = wish.quality == Quality.FAST and gpu_encoding_works(Tools.from_settings(settings))
    if (old := _same(session, settings, version, wish, rate)) is not None:
        return old, False

    plan = EditPlan.model_validate(version.plan)
    seconds = plan.length_ms / 1000
    check_disk_space(settings, round(seconds * (50 if wish.size == ULTRA_HD else 16) / 8 * 1e6))
    render = Render(
        id=uuid.uuid4(),
        clip_id=clip.id,
        version_id=version.id,
        width=wish.size.width,
        height=wish.size.height,
        frame_rate_num=rate.numerator,
        frame_rate_den=rate.denominator,
        quality=wish.quality,
    )
    storage = Storage(settings.data_dir)
    params = RenderTask(
        clip_id=str(clip.id),
        render_id=str(render.id),
        source=source.asset.path,
        source_width=source.width,
        source_height=source.height,
        video_stream=source.asset.details["video_stream"],
        audio_stream=source.asset.details["audio_stream"],
        rate_num=rate.numerator,
        rate_den=rate.denominator,
        width=wish.size.width,
        height=wish.size.height,
        quality=wish.quality,
        plan=plan,
        output=storage.relative(storage.export_path(clip.project_id, render.id)),
    ).model_dump(mode="json")
    job, _ = job_service.create_job(
        session,
        stage=STAGE,
        queue=JobQueue.GPU if is_gpu else JobQueue.CPU,
        params=params,
        stage_key=job_service.make_stage_key(STAGE, params),
        max_attempts=settings.job_max_attempts,
        project_id=clip.project_id,
    )
    render.job_id = job.id
    session.add(render)
    session.commit()
    session.expire(clip, ["renders"])
    return render, True


def _same(
    session: Session, settings: Settings, version: ClipVersion, wish: Wish, rate: Fraction
) -> Render | None:
    """An export with the same content that is finished, or on its way."""
    storage = Storage(settings.data_dir)
    for render in session.scalars(select(Render).where(Render.version_id == version.id)):
        if (render.width, render.height) != (wish.size.width, wish.size.height):
            continue
        if render.quality != wish.quality or render.frame_rate != rate:
            continue
        if render.path is not None and storage.exists(render.path):
            return render
        if render.job is not None and render.job.status in ACTIVE:
            return render
    return None


def save_render(session: Session, storage: Storage, job: Job, result: dict[str, Any]) -> None:
    """Store a finished export. Called by the worker, together with the end of the job."""
    made = RenderResult.model_validate(result)
    render = session.get(Render, uuid.UUID(job.params["render_id"]))
    if render is None:
        # You deleted the export or its clip in the meantime.
        storage.absolute(made.path).unlink(missing_ok=True)
        return
    render.path = made.path
    render.size_bytes = made.size_bytes
    render.duration_ms = made.duration_ms
    render.report = made.report.model_dump(mode="json")
    render.finished_at = utc_now()


def get_render(session: Session, render_id: uuid.UUID) -> Render:
    render = session.get(Render, render_id)
    if render is None:
        raise NotFoundError("This export does not exist any more.")
    return render


def find_file(session: Session, settings: Settings, render_id: uuid.UUID) -> tuple[Render, Path]:
    render = get_render(session, render_id)
    if render.path is None:
        raise ConflictError("This export is not finished yet.")
    path = Storage(settings.data_dir).absolute(render.path)
    if not path.is_file():
        raise NotFoundError("This file is missing from the data folder. Export the clip again.")
    return render, path


def list_renders(session: Session, project_id: uuid.UUID) -> Sequence[Render]:
    return session.scalars(
        select(Render)
        .join(Clip, Clip.id == Render.clip_id)
        .where(Clip.project_id == project_id)
        .order_by(Render.created_at.desc())
    ).all()


def delete_render(session: Session, settings: Settings, render_id: uuid.UUID) -> None:
    """Remove an export and its file. Only you do this, never ClipForge by itself."""
    render = get_render(session, render_id)
    refuse_if_waiting(session, Render.id == render_id)
    storage = Storage(settings.data_dir)
    path = storage.export_path(render.clip.project_id, render.id)
    try:
        path.unlink(missing_ok=True)
    except PermissionError as error:
        # Windows does not delete a file that is open.
        raise ConflictError(
            "This video is open in a player. Close it, then delete it again."
        ) from error
    if render.job is not None:
        # A worker that is busy with it notices that the job is gone, and stops.
        session.delete(render.job)
    session.delete(render)
    session.commit()


# One exact picture


def draw_picture(
    session: Session, settings: Settings, clip: Clip, choices: EditChoices, at_ms: float
) -> tuple[bytes, float]:
    """The picture that the finished clip will show, drawn with the real settings.

    Returns a JPEG file and the time of the picture in the finished clip.
    """
    from clipforge.engines.render.video import Render as Drawing
    from clipforge.engines.render.video import read_colours

    plan = editing.build_plan(session, settings, clip, choices)
    found = editing.find_source(settings, clip)
    tools = Tools.from_settings(settings)
    path = Storage(settings.data_dir).absolute(found.asset.path)
    video, audio = found.asset.details["video_stream"], found.asset.details["audio_stream"]
    # Drawing takes about a second. Nobody else should wait for this connection.
    session.rollback()
    with (
        _PICTURES,
        tempfile.TemporaryDirectory(prefix="clipforge-", ignore_cleanup_errors=True) as folder,
    ):
        try:
            source = SourceVideo(
                path=path,
                width=found.width,
                height=found.height,
                rate=found.rate,
                video_stream=video,
                audio_stream=audio,
                colours=read_colours(tools, path, video, found.height),
            )
            output = Path(folder) / "picture.jpg"
            drawing = Drawing(tools, plan, source, FULL_HD, Path(folder))
            time_ms = drawing.write_picture(output, at_ms)
            return output.read_bytes(), time_ms
        except EngineError as error:
            raise AppError(error.message) from error
