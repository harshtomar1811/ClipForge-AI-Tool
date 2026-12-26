"""Rules for background jobs.

A job moves through these states:

    pending -> processing -> completed
                          -> failed
                          -> cancelled
                          -> pending   (a temporary error or a lost worker)

Every change is one UPDATE that also checks the old state. If two processes try
the same change, the database lets exactly one of them succeed.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from clipforge.core.errors import ConflictError, NotFoundError
from clipforge.db.models import Job, JobQueue, JobStatus
from clipforge.db.types import utc_now

FINISHED = (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED)


def make_stage_key(stage: str, inputs: dict[str, Any]) -> str:
    """Fingerprint a stage and its inputs.

    The same inputs always give the same key, whatever their order. One changed
    value gives a different key.
    """
    text = json.dumps(inputs, sort_keys=True, separators=(",", ":"), default=str)
    return f"{stage}:{hashlib.sha256(text.encode()).hexdigest()[:40]}"


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    """What a worker needs to run a job, copied out of the database."""

    id: uuid.UUID
    stage: str
    params: dict[str, Any]
    attempt: int
    max_attempts: int


def _update(session: Session, *conditions: Any, **values: Any) -> bool:
    """Change jobs that match, and say whether any did."""
    result = session.execute(
        update(Job).where(*conditions).values(**values).execution_options(synchronize_session=False)
    )
    assert isinstance(result, CursorResult)  # noqa: S101
    return result.rowcount > 0


# Used by the API


def create_job(
    session: Session,
    *,
    stage: str,
    queue: JobQueue,
    params: dict[str, Any],
    stage_key: str,
    max_attempts: int,
    project_id: uuid.UUID | None = None,
) -> tuple[Job, bool]:
    """Create a job, or return the existing one that does the same work.

    The second value is True when the job still has to be sent to the queue.
    """
    same_work = select(Job).where(Job.stage_key == stage_key)
    if existing := session.scalar(same_work):
        return existing, False
    job = Job(
        project_id=project_id,
        stage=stage,
        queue=queue,
        params=params,
        stage_key=stage_key,
        max_attempts=max_attempts,
        message="Waiting for a worker",
    )
    try:
        with session.begin_nested():
            session.add(job)
    except IntegrityError:
        # Another request stored the same key a moment ago. Use that job.
        return session.scalars(same_work).one(), False
    return job, True


def get_job(session: Session, job_id: uuid.UUID) -> Job:
    job = session.get(Job, job_id, populate_existing=True)
    if job is None:
        raise NotFoundError("This job does not exist.", details={"job_id": str(job_id)})
    return job


def list_jobs(
    session: Session,
    *,
    limit: int,
    offset: int,
    stage: str | None = None,
    statuses: Sequence[JobStatus] = (),
    only_projects: bool = False,
) -> tuple[Sequence[Job], int]:
    """The newest jobs first, and how many match in total."""
    conditions: list[Any] = []
    if stage:
        conditions.append(Job.stage == stage)
    if statuses:
        conditions.append(Job.status.in_(statuses))
    if only_projects:
        conditions.append(Job.project_id.is_not(None))
    total = session.scalar(select(func.count()).select_from(Job).where(*conditions)) or 0
    jobs = session.scalars(
        select(Job)
        .options(joinedload(Job.project))
        .where(*conditions)
        .order_by(Job.created_at.desc(), Job.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return jobs, total


def request_cancel(session: Session, job_id: uuid.UUID) -> Job:
    """Cancel a waiting job now, or ask the worker to stop a running one."""
    now = utc_now()
    waiting = _update(
        session,
        Job.id == job_id,
        Job.status == JobStatus.PENDING,
        status=JobStatus.CANCELLED,
        cancel_requested=True,
        retry_at=None,
        finished_at=now,
        message="Cancelled before it started",
    )
    if not waiting:
        running = _update(
            session,
            Job.id == job_id,
            Job.status == JobStatus.PROCESSING,
            cancel_requested=True,
            message="Stopping",
        )
        if not running:
            job = get_job(session, job_id)
            if job.status != JobStatus.CANCELLED:
                raise ConflictError(
                    "This job has already finished.", details={"status": job.status}
                )
    return get_job(session, job_id)


def restart_job(session: Session, job_id: uuid.UUID, *, extra_attempts: int) -> bool:
    """Put a job that has ended back in line. Returns False if it has not ended.

    The attempt number keeps counting up. It must never repeat, because it is what
    locks out a worker that still holds an old attempt.
    """
    return _update(
        session,
        Job.id == job_id,
        Job.status.in_(FINISHED),
        status=JobStatus.PENDING,
        progress=0.0,
        message="Waiting for a worker",
        max_attempts=Job.attempt + extra_attempts,
        cancel_requested=False,
        retry_at=None,
        result=None,
        error_code=None,
        error_message=None,
        started_at=None,
        finished_at=None,
    )


def retry_job(session: Session, job_id: uuid.UUID, *, extra_attempts: int) -> Job:
    """Run a failed or cancelled job again."""
    job = get_job(session, job_id)
    if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED) or not restart_job(
        session, job_id, extra_attempts=extra_attempts
    ):
        raise ConflictError(
            "Only failed or cancelled jobs can be tried again.", details={"status": job.status}
        )
    return get_job(session, job_id)


def mark_not_queued(session: Session, job_id: uuid.UUID, reason: str) -> None:
    """Record that a new job never reached the queue."""
    _update(
        session,
        Job.id == job_id,
        Job.status == JobStatus.PENDING,
        status=JobStatus.FAILED,
        finished_at=utc_now(),
        message="Could not be queued",
        error_code="queue_unavailable",
        error_message=reason,
    )


# Used by the workers


def claim_job(session: Session, job_id: uuid.UUID) -> ClaimedJob | None:
    """Take a waiting job. Returns None if it is not available any more."""
    now = utc_now()
    claimed = _update(
        session,
        Job.id == job_id,
        Job.status == JobStatus.PENDING,
        Job.retry_at.is_(None),
        status=JobStatus.PROCESSING,
        attempt=Job.attempt + 1,
        progress=0.0,
        message="Starting",
        started_at=now,
        heartbeat_at=now,
        error_code=None,
        error_message=None,
    )
    if not claimed:
        return None
    job = get_job(session, job_id)
    return ClaimedJob(job.id, job.stage, dict(job.params), job.attempt, job.max_attempts)


def _owned_by(claim: ClaimedJob) -> tuple[Any, ...]:
    """Match the job only while this attempt still owns it."""
    return (
        Job.id == claim.id,
        Job.status == JobStatus.PROCESSING,
        Job.attempt == claim.attempt,
    )


class JobLostError(Exception):
    """This job was deleted, or another worker took it over, so this one must stop."""


def beat(
    session: Session,
    claim: ClaimedJob,
    *,
    progress: float | None = None,
    message: str | None = None,
) -> bool:
    """Save progress and show that the worker is alive.

    Returns True if the user asked to cancel. Raises JobLostError if the job was
    given to another worker.
    """
    values: dict[str, Any] = {"heartbeat_at": utc_now()}
    if progress is not None:
        values["progress"] = min(max(progress, 0.0), 1.0)
    if message is not None:
        values["message"] = message[:300]
    if not _update(session, *_owned_by(claim), **values):
        raise JobLostError(str(claim.id))
    return bool(session.scalar(select(Job.cancel_requested).where(Job.id == claim.id)))


def complete_job(session: Session, claim: ClaimedJob, result: dict[str, Any]) -> bool:
    return _update(
        session,
        *_owned_by(claim),
        status=JobStatus.COMPLETED,
        progress=1.0,
        message="Finished",
        result=result,
        finished_at=utc_now(),
    )


def cancel_running_job(session: Session, claim: ClaimedJob) -> bool:
    return _update(
        session,
        *_owned_by(claim),
        status=JobStatus.CANCELLED,
        message="Cancelled",
        finished_at=utc_now(),
    )


def fail_job(
    session: Session,
    claim: ClaimedJob,
    *,
    code: str,
    message: str,
    retryable: bool,
    retry_delay_seconds: float,
) -> bool:
    """Record a failure, and plan another attempt if that could help.

    Returns True if the job will run again. The delay doubles each time.
    """
    now = utc_now()
    if retryable and claim.attempt < claim.max_attempts:
        delay = retry_delay_seconds * 2 ** (claim.attempt - 1)
        return _update(
            session,
            *_owned_by(claim),
            status=JobStatus.PENDING,
            retry_at=now + timedelta(seconds=delay),
            message=f"Attempt {claim.attempt} failed. Trying again soon.",
            error_code=code,
            error_message=message,
        )
    _update(
        session,
        *_owned_by(claim),
        status=JobStatus.FAILED,
        message="Failed",
        error_code=code,
        error_message=message,
        finished_at=now,
    )
    return False


def recover_lost_jobs(session: Session, queue: JobQueue, *, stale_before: datetime) -> int:
    """Rescue jobs whose worker stopped without saying so. Returns how many."""
    stale = session.execute(
        select(Job.id, Job.attempt, Job.max_attempts, Job.cancel_requested).where(
            Job.queue == queue,
            Job.status == JobStatus.PROCESSING,
            Job.heartbeat_at < stale_before,
        )
    ).all()
    now = utc_now()
    recovered = 0
    for job_id, attempt, max_attempts, cancel_requested in stale:
        values: dict[str, Any]
        if cancel_requested:
            values = {
                "status": JobStatus.CANCELLED,
                "message": "Cancelled",
                "finished_at": now,
            }
        elif attempt < max_attempts:
            values = {
                "status": JobStatus.PENDING,
                "retry_at": now,
                "message": "The worker stopped. Starting again.",
            }
        else:
            values = {
                "status": JobStatus.FAILED,
                "finished_at": now,
                "message": "Failed",
                "error_code": "worker_lost",
                "error_message": f"The worker stopped during each of {attempt} attempts.",
            }
        recovered += _update(
            session,
            Job.id == job_id,
            Job.status == JobStatus.PROCESSING,
            Job.attempt == attempt,
            Job.heartbeat_at < stale_before,
            **values,
        )
    return recovered


def take_due_retries(session: Session, queue: JobQueue) -> list[uuid.UUID]:
    """Jobs whose waiting time is over. Each is returned to only one caller."""
    now = utc_now()
    due = session.scalars(
        select(Job.id).where(
            Job.queue == queue, Job.status == JobStatus.PENDING, Job.retry_at <= now
        )
    ).all()
    return [
        job_id
        for job_id in due
        if _update(
            session,
            Job.id == job_id,
            Job.status == JobStatus.PENDING,
            Job.retry_at <= now,
            retry_at=None,
        )
    ]


def postpone(session: Session, job_id: uuid.UUID, seconds: float) -> None:
    """Try to queue this job again later, because the queue did not answer."""
    _update(
        session,
        Job.id == job_id,
        Job.status == JobStatus.PENDING,
        retry_at=utc_now() + timedelta(seconds=seconds),
    )


def active_job_ids(session: Session) -> set[uuid.UUID]:
    active = (JobStatus.PENDING, JobStatus.PROCESSING)
    return set(session.scalars(select(Job.id).where(Job.status.in_(active))))


def waiting_jobs(session: Session, queue: JobQueue) -> Sequence[uuid.UUID]:
    """Every job that should have a message in the queue, oldest first."""
    return session.scalars(
        select(Job.id)
        .where(Job.queue == queue, Job.status == JobStatus.PENDING, Job.retry_at.is_(None))
        .order_by(Job.created_at)
    ).all()
