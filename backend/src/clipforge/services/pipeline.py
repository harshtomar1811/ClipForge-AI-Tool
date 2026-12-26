"""Decides which stage runs next for a project.

The order is not written down as a fixed list. Each step says what it needs, and
a step may start as soon as those files exist:

    download -> steady -> audio
         |          \\--> preview
         \\-> thumbnail

`download` only happens for links, and `steady` only for videos with an uneven
frame rate. A step whose result already exists is skipped.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db.models import (
    AssetKind,
    Job,
    JobQueue,
    JobStatus,
    MediaAsset,
    Project,
    SourceType,
)
from clipforge.engines.media.encoders import gpu_encoding_works
from clipforge.engines.media.tools import Tools
from clipforge.engines.media.youtube import find_video_id
from clipforge.schemas.media import AssetResult, SourceFacts
from clipforge.services import jobs as job_service
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

Assets = dict[AssetKind, MediaAsset]

# Raise this number after changing how files are made. Old results then no longer
# match, and "prepare again" replaces them.
RECIPE = 1


@dataclass(frozen=True, slots=True)
class Step:
    """One step of the pipeline."""

    stage: str
    label: str
    makes: AssetKind
    file_name: str
    # Does this project need the step at all? None means: not known yet.
    applies: Callable[[Project, Assets], bool | None]
    # Which file does the step read? None means: it does not exist yet.
    reads: Callable[[Assets], MediaAsset | None]
    # Large encodes use the graphics card when it can encode.
    encodes_video: bool = False


def _is_uneven(assets: Assets) -> bool | None:
    source = assets.get(AssetKind.SOURCE)
    return bool(source.details["variable_frame_rate"]) if source else None


def _working_video(assets: Assets) -> MediaAsset | None:
    """The video that all later steps read: the steady copy if one is needed."""
    if _is_uneven(assets):
        return assets.get(AssetKind.STEADY)
    return assets.get(AssetKind.SOURCE)


def _always(_: Project, __: Assets) -> bool:
    return True


STEPS = (
    Step(
        stage="download",
        label="Download the video",
        makes=AssetKind.SOURCE,
        file_name="",
        applies=lambda project, _: project.source_type == SourceType.YOUTUBE,
        reads=lambda _: None,
    ),
    Step(
        stage="thumbnail",
        label="Choose a picture",
        makes=AssetKind.THUMBNAIL,
        file_name="thumbnail.jpg",
        applies=_always,
        reads=lambda assets: assets.get(AssetKind.SOURCE),
    ),
    Step(
        stage="steady",
        label="Even out the frame rate",
        makes=AssetKind.STEADY,
        file_name="steady.mp4",
        applies=lambda _, assets: _is_uneven(assets),
        reads=lambda assets: assets.get(AssetKind.SOURCE),
        encodes_video=True,
    ),
    Step(
        stage="audio",
        label="Extract the sound",
        makes=AssetKind.AUDIO,
        file_name="audio.wav",
        applies=_always,
        reads=_working_video,
    ),
    Step(
        stage="preview",
        label="Make the preview",
        makes=AssetKind.PREVIEW,
        file_name="preview.mp4",
        applies=_always,
        reads=_working_video,
        encodes_video=True,
    ),
)

LABELS = {step.stage: step.label for step in STEPS} | {"self_test": "Self-test"}


class Pipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = Storage(settings.data_dir)
        # Asked here, before any database change begins. The first test takes about
        # a second, and nothing else could write during that time.
        self._encodes_on_gpu = gpu_encoding_works(Tools.from_settings(settings))

    def advance(self, session: Session, project: Project, *, again: bool = False) -> list[Job]:
        """Create every job that can start now. The caller sends them to the queue.

        With `again`, failed and cancelled steps get another chance, and finished
        steps are repeated if their file has disappeared.
        """
        assets = load_assets(session, project)
        started = []
        for step in STEPS:
            if not step.applies(project, assets):
                continue
            params = self._params(step, project, assets)
            if params is None:
                continue  # Its input does not exist yet.
            job, is_new = job_service.create_job(
                session,
                stage=step.stage,
                queue=self._queue(step),
                params=params,
                stage_key=job_service.make_stage_key(step.stage, params),
                max_attempts=self.settings.job_max_attempts,
                project_id=project.id,
            )
            if is_new or (again and self._should_repeat(session, step, job, assets)):
                started.append(job)
        return started

    def finish_step(
        self, session: Session, job_id: uuid.UUID, stage: str, result: dict[str, Any]
    ) -> list[Job]:
        """Save what a stage made, and create the jobs that were waiting for it."""
        job = job_service.get_job(session, job_id)
        if job.project_id is None:
            return []
        project = session.get_one(Project, job.project_id)
        step = next(step for step in STEPS if step.stage == stage)
        made = AssetResult.model_validate(result)
        if made.title and project.title == project.source_name:
            project.title = made.title  # You gave no name, so use the video's own.

        old = load_assets(session, project).get(step.makes)
        if old is not None:
            session.delete(old)
            session.flush()
        session.add(
            MediaAsset(project_id=project.id, kind=step.makes, **made.model_dump(exclude={"title"}))
        )
        session.flush()
        return self.advance(session, project)

    def _params(self, step: Step, project: Project, assets: Assets) -> dict[str, Any] | None:
        if step.stage == "download":
            return {
                "project_id": str(project.id),
                "video_id": find_video_id(project.source_name),
                "max_height": project.import_options.get("max_height", 1080),
            }
        source = step.reads(assets)
        if source is None:
            return None
        return {
            "input": source.path,
            "output": self.storage.relative(self.storage.work_path(project.id, step.file_name)),
            "facts": SourceFacts.of(source).model_dump(),
            "recipe": RECIPE,
        }

    def _queue(self, step: Step) -> JobQueue:
        return JobQueue.GPU if step.encodes_video and self._encodes_on_gpu else JobQueue.CPU

    def _should_repeat(self, session: Session, step: Step, job: Job, assets: Assets) -> bool:
        if job.status == JobStatus.COMPLETED:
            asset = assets.get(step.makes)
            if asset is not None and self.storage.exists(asset.path):
                return False
            logger.info("A finished file is missing, making it again", extra={"stage": step.stage})
        return job_service.restart_job(
            session, job.id, extra_attempts=self.settings.job_max_attempts
        )


def load_assets(session: Session, project: Project) -> Assets:
    rows = session.scalars(select(MediaAsset).where(MediaAsset.project_id == project.id))
    return {AssetKind(asset.kind): asset for asset in rows}
