"""Rules for projects: creating, finding, describing and deleting them."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any
from urllib.parse import quote

from sqlalchemy import ColumnElement, case, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from clipforge.core.config import Settings
from clipforge.core.errors import ConflictError, NotFoundError
from clipforge.db.models import (
    AssetKind,
    Clip,
    Job,
    JobStatus,
    MediaAsset,
    Project,
    Render,
    SourceType,
    Transcript,
)
from clipforge.db.types import utc_now
from clipforge.engines.highlights.types import Wish
from clipforge.engines.media.inspect import VideoFacts
from clipforge.engines.media.youtube import video_address
from clipforge.engines.speech.models import DETECTION_MODELS, SPEAKER_MODEL, ModelStore
from clipforge.engines.speech.types import Language
from clipforge.schemas.project import ProjectStatus
from clipforge.schemas.transcript import SpeechOptions
from clipforge.services import jobs as job_service
from clipforge.services.assets import describe_video
from clipforge.services.pipeline import (
    FIND_CLIPS,
    SIDE_STAGES,
    SPEECH_STAGES,
    STEPS,
    Pipeline,
    load_assets,
    look_at,
)
from clipforge.services.posts import refuse_if_waiting
from clipforge.storage.files import Storage, move_into_place


def _has_job(*statuses: JobStatus) -> ColumnElement[bool]:
    return exists().where(Job.project_id == Project.id, Job.status.in_(statuses))


def _has_preparation(*statuses: JobStatus) -> ColumnElement[bool]:
    """A failed search for clips does not make the video itself unusable."""
    return exists().where(
        Job.project_id == Project.id, Job.status.in_(statuses), Job.stage.not_in(SIDE_STAGES)
    )


# Calculated from the jobs in every query, and never stored. A stored status could
# disagree with the jobs after a crash. This one cannot.
project_status = case(
    (_has_job(JobStatus.PENDING, JobStatus.PROCESSING), ProjectStatus.PROCESSING.value),
    (_has_preparation(JobStatus.FAILED), ProjectStatus.FAILED.value),
    (_has_preparation(JobStatus.CANCELLED), ProjectStatus.CANCELLED.value),
    else_=ProjectStatus.READY.value,
)


ACTIVE = (JobStatus.PENDING, JobStatus.PROCESSING)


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
    clips: int
    exports: int
    used_bytes: int


def clean_title(text: str) -> str:
    """A usable title from a file name or typed text."""
    printable = "".join(character for character in text if character.isprintable())
    return " ".join(printable.split())[:200]


def _wishes(find_clips: Wish | None) -> dict[str, Any]:
    return {FIND_CLIPS: find_clips.model_dump()} if find_clips else {}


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
    language: str = "auto",
    speaker_count: int | None = None,
    find_clips: Wish | None = None,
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
        import_options=_wishes(find_clips),
        language=language,
        speaker_count=speaker_count,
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
    language: str = "auto",
    speaker_count: int | None = None,
    find_clips: Wish | None = None,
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
        import_options={"max_height": max_height, **_wishes(find_clips)},
        rights_confirmed_at=utc_now(),
        language=language,
        speaker_count=speaker_count,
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
        .options(
            selectinload(Project.assets),
            selectinload(Project.jobs),
            selectinload(Project.transcripts).load_only(Transcript.id),
            selectinload(Project.clips).load_only(Clip.id),
        )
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
        .options(
            selectinload(Project.assets),
            selectinload(Project.jobs),
            selectinload(Project.transcripts).load_only(Transcript.id),
            selectinload(Project.clips).load_only(Clip.id),
        )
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


def request_transcript(
    session: Session,
    settings: Settings,
    project_id: uuid.UUID,
    *,
    language: str,
    speaker_count: int | None,
) -> list[Job]:
    """Make the transcript, or make it again with other choices.

    Results that no longer fit are removed first: words in another language, or
    turns for another number of speakers. Finished transcripts are kept.
    """
    pipeline = Pipeline(settings)
    project, _ = get_project(session, project_id)
    speech_jobs = {job.stage: job for job in project.jobs if job.stage in SPEECH_STAGES}
    if any(job.status in ACTIVE for job in speech_jobs.values()):
        raise ConflictError("The transcript is being made right now. Wait, or cancel it first.")
    project.language, project.speaker_count = language, speaker_count
    session.flush()

    outdated: set[str] = set()
    now = look_at(settings, project, load_assets(session, project))
    for step in STEPS:
        job = speech_jobs.get(step.stage)
        if job is None:
            continue
        params = pipeline.params(step, now) if step.applies(now) else None
        is_same = params is not None and params == job.params
        if is_same and not (step.stage == "transcript" and outdated):
            continue
        outdated.add(step.stage)
        session.delete(job)
        asset = now.assets.pop(step.makes, None)
        if asset is not None:
            session.delete(asset)
    session.flush()
    jobs = pipeline.advance(session, project, again=True)
    session.commit()
    return jobs


def speech_options(settings: Settings) -> SpeechOptions:
    """What the installed models can do."""
    store = ModelStore(settings.model_dir)
    chosen = {
        Language.ENGLISH: settings.english_model,
        Language.HINDI: settings.hindi_model,
        Language.HINGLISH: settings.hinglish_model,
    }
    return SpeechOptions(
        languages=[language for language, name in chosen.items() if store.is_installed(name)],
        can_detect_language=any(store.is_installed(name) for name in DETECTION_MODELS),
        can_separate_speakers=store.is_installed(SPEAKER_MODEL.name),
    )


def plain_file_name(title: str, otherwise: str) -> str:
    """A title without the characters that Windows forbids in file names."""
    name = "".join(
        " " if letter in '<>:"/\\|?*' or not letter.isprintable() else letter for letter in title
    )
    return " ".join(name.split())[:120].strip(". ") or otherwise


def safe_file_name(title: str) -> str:
    """A title as a file name, written so that it is allowed in a web header."""
    return quote(plain_file_name(title, "transcript"))


def cancel_project(session: Session, project_id: uuid.UUID) -> None:
    """Stop every step of a project that is waiting or running."""
    project, _ = get_project(session, project_id)
    for job in project.jobs:
        if job.status in ACTIVE:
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
    refuse_if_waiting(session, Clip.project_id == project_id)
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
    clips = session.scalar(select(func.count()).select_from(Clip)) or 0
    prepared = session.scalar(select(func.sum(MediaAsset.size_bytes)))
    exports, exported = session.execute(
        select(func.count(), func.sum(Render.size_bytes)).where(Render.path.is_not(None))
    ).one()
    return Summary(
        projects=projects,
        processing=processing or 0,
        video_ms=int(video_ms or 0),
        clips=clips,
        exports=exports,
        used_bytes=int(prepared or 0) + int(exported or 0),
    )
