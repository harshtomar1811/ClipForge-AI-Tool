"""Background jobs: watch them, cancel them, try them again, start a self-test."""

import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.core.errors import QueueUnavailableError
from clipforge.db.models import JobStatus
from clipforge.jobs.dispatch import dispatch, dispatch_all
from clipforge.schemas.job import JobList, JobRead, SelfTestRequest
from clipforge.services import jobs as job_service
from clipforge.services.views import read_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/self-test", status_code=HTTPStatus.ACCEPTED, summary="Start a self-test job")
def start_self_test(
    request: SelfTestRequest, session: SessionDep, settings: SettingsDep
) -> JobRead:
    # Every self-test is new work, so a random value makes its key unique.
    params = {"duration_seconds": request.duration_seconds, "nonce": uuid.uuid4().hex}
    job, is_new = job_service.create_job(
        session,
        stage="self_test",
        queue=request.queue,
        params=params,
        stage_key=job_service.make_stage_key("self_test", params),
        max_attempts=settings.job_max_attempts,
    )
    # Save first, send second. A fast worker could otherwise look for a job that
    # is not in the database yet.
    session.commit()
    if is_new:
        try:
            dispatch(job.id, job.queue)
        except QueueUnavailableError as error:
            job_service.mark_not_queued(session, job.id, error.message)
            session.commit()
            raise
    return read_job(job)


@router.get("", summary="List jobs, newest first")
def list_jobs(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    stage: Annotated[str | None, Query(max_length=64, description="Only this kind of job.")] = None,
    status: Annotated[
        list[JobStatus] | None, Query(description="Only jobs in these states.")
    ] = None,
    only_projects: Annotated[bool, Query(description="Leave out self-tests.")] = False,
) -> JobList:
    jobs, total = job_service.list_jobs(
        session,
        limit=limit,
        offset=offset,
        stage=stage,
        statuses=status or (),
        only_projects=only_projects,
    )
    return JobList(items=[read_job(job) for job in jobs], total=total)


@router.get("/{job_id}", summary="Read one job")
def get_job(job_id: uuid.UUID, session: SessionDep) -> JobRead:
    return read_job(job_service.get_job(session, job_id))


@router.post("/{job_id}/cancel", summary="Cancel a job")
def cancel_job(job_id: uuid.UUID, session: SessionDep) -> JobRead:
    """A waiting job stops at once. A running one stops within a few seconds."""
    job = job_service.request_cancel(session, job_id)
    session.commit()
    return read_job(job)


@router.post("/{job_id}/retry", summary="Try a failed or cancelled job again")
def retry_job(job_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> JobRead:
    job = job_service.retry_job(session, job_id, extra_attempts=settings.job_max_attempts)
    session.commit()
    dispatch_all([job])
    return read_job(job)
