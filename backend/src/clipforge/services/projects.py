"""Rules for projects: creating, finding, describing and deleting them."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath

from sqlalchemy import ColumnElement, case, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from clipforge.core.config import Settings
from clipforge.core.errors import ConflictError, NotFoundError
from clipforge.db.models import (
    AssetKind,
    Job,
    JobStatus,
    MediaAsset,
    Project,
    SourceType,
)
from clipforge.db.types import utc_now
from clipforge.engines.media.inspect import VideoFacts
from clipforge.engines.media.youtube import video_address
from clipforge.schemas.project import ProjectStatus
from clipforge.services import jobs as job_service
from clipforge.services.assets import describe_video
from clipforge.services.pipeline import Pipeline
from clipforge.storage.files import Storage, move_into_place


def _has_job(*statuses: JobStatus) -> ColumnElement[bool]:
    return exists().where(Job.project_id == Project.id, Job.status.in_(statuses))


# Calculated from the jobs in every query, and never stored. A stored status could
# disagree with the jobs after a crash. This one cannot.
project_status = case(
    (_has_job(JobStatus.PENDING, JobStatus.PROCESSING), ProjectStatus.PROCESSING.value),
    (_has_job(JobStatus.FAILED), ProjectStatus.FAILED.value),
    (_has_job(JobStatus.CANCELLED), ProjectStatus.CANCELLED.value),
    else_=ProjectStatus.READY.value,
)


class DuplicateVideoError(ConflictError):
    code = "duplicate_video"

    def __init__(self, existing: Project) -> None:
        super().__init__(
            f'You already added this video. It is in the project "{existing.title}".',
            details={"project_id": str(existing.id), "title": existing.title},
        )


@dataclass(frozen=True, slots=True)
class Summary:
    projects: int
    processing: int
    video_ms: int
    used_bytes: int


def clean_title(text: str) -> str:
    """A usable title from a file name or typed text."""
    printable = "".join(character for character in text if character.isprintable())
    return " ".join(printable.split())[:200]


def create_from_upload(
    session: Session,
    settings: Settings,
    *,
    upload: Path,
    file_name: str,
    title: str,
    facts: VideoFacts,
    sha256: str,
    allow_duplicate: bool,
) -> tuple[Project, list[Job]]:
    """Turn a checked upload into a project, and create its first jobs."""
    if not allow_duplicate:
        same = select(Project).join(MediaAsset).where(MediaAsset.sha256 == sha256).limit(1)
        if existing := session.scalar(same):
            raise DuplicateVideoError(existing)

    name = PurePath(file_name.replace("\\", "/")).name
    project = Project(
        id=uuid.uuid4(),
        title=clean_title(title) or clean_title(PurePath(name).stem) or "Untitled video",
        source_type=SourceType.UPLOAD,
        source_name=clean_title(name) or "video",
    )
    pipeline = Pipeline(settings)
    storage = pipeline.storage
    storage.create_project_dirs(project.id)
    final = storage.source_path(project.id, PurePath(name).suffix.lower())
    try:
        move_into_place(upload, final)
        asset = describe_video(storage, final, facts, sha256=sha256)
        session.add(project)
        session.flush()
        session.add(
            MediaAsset(
                project_id=project.id,
                kind=AssetKind.SOURCE,
                **asset.model_dump(exclude={"title"}),
            )
        )
        session.flush()
        jobs = pipeline.advance(session, project)
        session.commit()
    except Exception:
        # Without the database rows nobody would ever find these files again.
        storage.delete_project(project.id)
        raise
    return project, jobs


def create_from_link(
    session: Session,
    settings: Settings,
    *,
    video_id: str,
    title: str,
    max_height: int,
    allow_duplicate: bool,
) -> tuple[Project, list[Job]]:
    """Create a project whose first job downloads the video."""
    address = video_address(video_id)
    if not allow_duplicate:
        same = select(Project).where(Project.source_name == address).limit(1)
        if existing := session.scalar(same):
            raise DuplicateVideoError(existing)
    project = Project(
        id=uuid.uuid4(),
        title=clean_title(title) or address,
        source_type=SourceType.YOUTUBE,
        source_name=address,
        import_options={"max_height": max_height},
        rights_confirmed_at=utc_now(),
    )
    pipeline = Pipeline(settings)
    pipeline.storage.create_project_dirs(project.id)
    session.add(project)
    session.flush()
    jobs = pipeline.advance(session, project)
    session.commit()
    return project, jobs


def get_project(session: Session, project_id: uuid.UUID) -> tuple[Project, ProjectStatus]:
    row = session.execute(
        select(Project, project_status)
        .where(Project.id == project_id)
        .options(selectinload(Project.assets), selectinload(Project.jobs))
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise NotFoundError("This project does not exist.", details={"project_id": str(project_id)})
    return row[0], ProjectStatus(row[1])


def list_projects(
    session: Session,
    *,
    limit: int,
    offset: int,
    search: str = "",
    status: ProjectStatus | None = None,
) -> tuple[Sequence[tuple[Project, ProjectStatus]], int]:
    """The newest projects first, and how many match in total."""
    conditions: list[ColumnElement[bool]] = []
    if words := search.strip():
        conditions.append(
            or_(
                Project.title.icontains(words, autoescape=True),
                Project.source_name.icontains(words, autoescape=True),
            )
        )
    if status is not None:
        conditions.append(project_status == status.value)
    total = session.scalar(select(func.count()).select_from(Project).where(*conditions)) or 0
    rows = session.execute(
        select(Project, project_status)
        .where(*conditions)
        .options(selectinload(Project.assets), selectinload(Project.jobs))
        .order_by(Project.created_at.desc(), Project.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [(project, ProjectStatus(value)) for project, value in rows], total


def rename_project(session: Session, project_id: uuid.UUID, title: str) -> None:
    project, _ = get_project(session, project_id)
    project.title = clean_title(title)
    session.commit()


def prepare_again(session: Session, settings: Settings, project_id: uuid.UUID) -> list[Job]:
    """Repeat failed, cancelled and missing steps. Finished steps are skipped."""
    pipeline = Pipeline(settings)
    project, _ = get_project(session, project_id)
    jobs = pipeline.advance(session, project, again=True)
    session.commit()
    return jobs


def cancel_project(session: Session, project_id: uuid.UUID) -> None:
    """Stop every step of a project that is waiting or running."""
    project, _ = get_project(session, project_id)
    for job in project.jobs:
        if job.status in (JobStatus.PENDING, JobStatus.PROCESSING):
            try:
                job_service.request_cancel(session, job.id)
            except ConflictError:
                continue  # It finished a moment ago.
    session.commit()


def delete_project(session: Session, settings: Settings, project_id: uuid.UUID) -> None:
    """Delete the rows first, then the files.

    A worker that is busy with this project notices within a second that its job
    is gone, and stops.
    """
    project, _ = get_project(session, project_id)
    session.delete(project)
    session.commit()
    Storage(settings.data_dir).delete_project(project_id)


def summarise(session: Session) -> Summary:
    projects = session.scalar(select(func.count()).select_from(Project)) or 0
    processing = session.scalar(
        select(func.count())
        .select_from(Project)
        .where(project_status == ProjectStatus.PROCESSING.value)
    )
    is_source = MediaAsset.kind == AssetKind.SOURCE
    video_ms = session.scalar(select(func.sum(MediaAsset.duration_ms)).where(is_source))
    used = session.scalar(select(func.sum(MediaAsset.size_bytes)))
    return Summary(projects, processing or 0, int(video_ms or 0), int(used or 0))
