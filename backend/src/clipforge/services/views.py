"""Turns database rows into what the web page needs."""

from clipforge.db.models import (
    AssetKind,
    Job,
    JobQueue,
    JobStatus,
    MediaAsset,
    Project,
    SourceType,
)
from clipforge.schemas.job import JobRead
from clipforge.schemas.media import AssetRead
from clipforge.schemas.project import ProjectDetail, ProjectRead, ProjectStatus, StepRead
from clipforge.services.pipeline import LABELS, STEPS


def read_job(job: Job) -> JobRead:
    return JobRead(
        id=job.id,
        stage=job.stage,
        label=LABELS.get(job.stage, job.stage),
        project_id=job.project_id,
        project_title=job.project.title if job.project else None,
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


def _steps(project: Project, assets: dict[AssetKind, MediaAsset]) -> list[StepRead]:
    """Every step this project needs, also those that have not started."""
    newest: dict[str, Job] = {job.stage: job for job in project.jobs}
    steps = []
    for step in STEPS:
        # An unknown answer counts as "no". The step appears once it is certain.
        if not step.applies(project, assets):
            continue
        job = newest.get(step.stage)
        steps.append(
            StepRead(
                stage=step.stage,
                label=step.label,
                status=JobStatus(job.status) if job else None,
                progress=job.progress if job else 0.0,
            )
        )
    return steps


def read_project(project: Project, status: ProjectStatus) -> ProjectRead:
    assets = {AssetKind(asset.kind): asset for asset in project.assets}
    source = assets.get(AssetKind.SOURCE)
    thumbnail = assets.get(AssetKind.THUMBNAIL)
    preview = assets.get(AssetKind.PREVIEW)
    steps = _steps(project, assets)
    failed = next((job for job in project.jobs if job.status == JobStatus.FAILED), None)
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
    )


def read_project_detail(project: Project, status: ProjectStatus) -> ProjectDetail:
    assets = {AssetKind(asset.kind): asset for asset in project.assets}
    return ProjectDetail(
        **read_project(project, status).model_dump(),
        steps=_steps(project, assets),
        assets=[AssetRead.of(asset) for asset in project.assets],
        jobs=[read_job(job) for job in project.jobs],
    )
