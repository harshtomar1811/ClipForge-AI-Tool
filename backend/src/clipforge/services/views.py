"""Turns database rows into what the web page needs."""

from collections.abc import Sequence

from clipforge.core.config import Settings
from clipforge.db.models import (
    AssetKind,
    Job,
    JobQueue,
    JobStatus,
    MediaAsset,
    Project,
    SourceType,
    Speaker,
    Transcript,
    TranscriptSegment,
)
from clipforge.engines.speech.types import Filler, Language, Mark, RunReport
from clipforge.schemas.job import JobRead
from clipforge.schemas.media import AssetRead
from clipforge.schemas.project import ProjectDetail, ProjectRead, ProjectStatus, StepRead
from clipforge.schemas.transcript import (
    Accuracy,
    SegmentRead,
    SpeakerRead,
    TranscriptRead,
    WordRead,
)
from clipforge.services.pipeline import LABELS, SIDE_STAGES, STEPS, look_at
from clipforge.services.transcripts import measure_accuracy


def read_job(job: Job) -> JobRead:
    return JobRead(
        id=job.id,
        stage=job.stage,
        label=LABELS.get(job.stage, job.stage),
        project_id=job.project_id,
        project_title=job.project.title if job.project else None,
        clip_id=job.params.get("clip_id"),
        queue=JobQueue(job.queue),
        status=JobStatus(job.status),
        progress=job.progress,
        message=job.message,
        attempt=job.attempt,
        max_attempts=job.max_attempts,
        cancel_requested=job.cancel_requested,
        result=job.result,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def _steps(
    settings: Settings, project: Project, assets: dict[AssetKind, MediaAsset]
) -> list[StepRead]:
    """Every step this project needs, also those that have not started."""
    now = look_at(settings, project, assets)
    newest: dict[str, Job] = {job.stage: job for job in project.jobs}
    steps = []
    for step in STEPS:
        # An unknown answer counts as "no". The step appears once it is certain.
        if not step.applies(now):
            continue
        job = newest.get(step.stage)
        if job is None and step.reads(now) is not None:
            # Its input is there, but nobody ever started it: this step is newer than
            # the project. It appears when it is needed.
            continue
        steps.append(
            StepRead(
                stage=step.stage,
                label=step.label,
                status=JobStatus(job.status) if job else None,
                progress=job.progress if job else 0.0,
            )
        )
    return steps


def read_project(settings: Settings, project: Project, status: ProjectStatus) -> ProjectRead:
    assets = {AssetKind(asset.kind): asset for asset in project.assets}
    source = assets.get(AssetKind.SOURCE)
    thumbnail = assets.get(AssetKind.THUMBNAIL)
    preview = assets.get(AssetKind.PREVIEW)
    steps = _steps(settings, project, assets)
    failed = next(
        (
            job
            for job in project.jobs
            if job.status == JobStatus.FAILED and job.stage not in SIDE_STAGES
        ),
        None,
    )
    return ProjectRead(
        id=project.id,
        title=project.title,
        status=status,
        progress=sum(step.progress for step in steps) / len(steps) if steps else 0.0,
        source_type=SourceType(project.source_type),
        source_name=project.source_name,
        created_at=project.created_at,
        duration_ms=source.duration_ms if source else None,
        width=source.width if source else None,
        height=source.height if source else None,
        size_bytes=sum(asset.size_bytes for asset in project.assets),
        thumbnail_id=thumbnail.id if thumbnail else None,
        preview_id=preview.id if preview else None,
        error_message=failed.error_message if failed else None,
        language=project.language,
        speaker_count=project.speaker_count,
        has_transcript=bool(project.transcripts),
        clips=len(project.clips),
    )


def read_project_detail(
    settings: Settings, project: Project, status: ProjectStatus
) -> ProjectDetail:
    assets = {AssetKind(asset.kind): asset for asset in project.assets}
    return ProjectDetail(
        **read_project(settings, project, status).model_dump(),
        steps=_steps(settings, project, assets),
        assets=[AssetRead.of(asset) for asset in project.assets],
        jobs=[read_job(job) for job in project.jobs],
    )


def read_speaker(speaker: Speaker) -> SpeakerRead:
    return SpeakerRead(
        id=speaker.id, position=speaker.position, label=speaker.label, name=speaker.name
    )


def read_segment(segment: TranscriptSegment) -> SegmentRead:
    return SegmentRead(
        id=segment.id,
        speaker_id=segment.speaker_id,
        start_ms=segment.start_ms,
        end_ms=segment.end_ms,
        text=segment.text,
        original_text=segment.original_text,
        is_checked=segment.is_checked,
        is_starred=segment.is_starred,
        words=[
            WordRead(
                text=word.text,
                start_ms=word.start_ms,
                end_ms=word.end_ms,
                confidence=word.confidence,
                filler=Filler(word.filler) if word.filler else None,
            )
            for word in segment.words
        ],
    )


def read_accuracy(transcript: Transcript) -> Accuracy:
    measured = measure_accuracy(transcript)
    return Accuracy(
        checked_segments=sum(segment.is_checked for segment in transcript.segments),
        checked_words=measured.words,
        wrong_words=measured.errors,
        word_error_rate=measured.rate,
    )


def read_transcript(transcript: Transcript, versions: Sequence[int]) -> TranscriptRead:
    return TranscriptRead(
        id=transcript.id,
        version=transcript.version,
        versions=list(versions),
        language=Language(transcript.language),
        duration_ms=transcript.duration_ms,
        created_at=transcript.created_at,
        speakers=[read_speaker(speaker) for speaker in transcript.speakers],
        segments=[read_segment(segment) for segment in transcript.segments],
        marks=[Mark.model_validate(mark) for mark in transcript.marks],
        runs=[RunReport.model_validate(run) for run in transcript.runs],
        accuracy=read_accuracy(transcript),
    )
