import uuid
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from clipforge.core.errors import ConflictError, NotFoundError
from clipforge.db.models import Job, JobQueue, JobStatus
from clipforge.db.types import utc_now
from clipforge.services import jobs
from clipforge.services.jobs import ClaimedJob


def _new_job(db: Session, key: str = "test:1", max_attempts: int = 3) -> Job:
    job, _ = jobs.create_job(
        db,
        stage="self_test",
        queue=JobQueue.CPU,
        params={"n": 1},
        stage_key=key,
        max_attempts=max_attempts,
    )
    db.commit()
    return job


def _claimed(db: Session, job: Job) -> ClaimedJob:
    claim = jobs.claim_job(db, job.id)
    db.commit()
    assert claim is not None
    return claim


def test_the_stage_key_depends_on_values_not_on_order() -> None:
    first = jobs.make_stage_key("cut", {"a": 1, "b": 2})
    assert first == jobs.make_stage_key("cut", {"b": 2, "a": 1})
    assert first != jobs.make_stage_key("cut", {"a": 1, "b": 3})
    assert first != jobs.make_stage_key("render", {"a": 1, "b": 2})
    assert len(first) <= 128


def test_the_same_work_is_stored_only_once(db: Session) -> None:
    first = _new_job(db, "same")
    second, is_new = jobs.create_job(
        db, stage="self_test", queue=JobQueue.CPU, params={}, stage_key="same", max_attempts=3
    )
    assert (second.id, is_new) == (first.id, False)


def test_only_one_worker_can_claim_a_job(db: Session) -> None:
    job = _new_job(db)
    assert _claimed(db, job).attempt == 1
    assert jobs.claim_job(db, job.id) is None


def test_a_normal_run(db: Session) -> None:
    claim = _claimed(db, _new_job(db))
    assert jobs.beat(db, claim, progress=0.5, message="Halfway") is False
    assert jobs.get_job(db, claim.id).progress == 0.5
    assert jobs.complete_job(db, claim, {"ok": True})
    job = jobs.get_job(db, claim.id)
    assert (job.status, job.progress, job.result) == (JobStatus.COMPLETED, 1.0, {"ok": True})
    assert job.finished_at is not None and job.finished_at.tzinfo is not None


def test_progress_stays_between_zero_and_one(db: Session) -> None:
    claim = _claimed(db, _new_job(db))
    jobs.beat(db, claim, progress=7)
    assert jobs.get_job(db, claim.id).progress == 1.0


def test_a_waiting_job_is_cancelled_at_once(db: Session) -> None:
    job = _new_job(db)
    assert jobs.request_cancel(db, job.id).status == JobStatus.CANCELLED
    assert jobs.claim_job(db, job.id) is None


def test_a_running_job_is_asked_to_stop(db: Session) -> None:
    claim = _claimed(db, _new_job(db))
    assert jobs.request_cancel(db, claim.id).status == JobStatus.PROCESSING
    assert jobs.beat(db, claim) is True
    jobs.cancel_running_job(db, claim)
    assert jobs.get_job(db, claim.id).status == JobStatus.CANCELLED


def test_a_finished_job_cannot_be_cancelled(db: Session) -> None:
    claim = _claimed(db, _new_job(db))
    jobs.complete_job(db, claim, {})
    with pytest.raises(ConflictError):
        jobs.request_cancel(db, claim.id)


def test_an_unknown_job_is_reported(db: Session) -> None:
    with pytest.raises(NotFoundError):
        jobs.request_cancel(db, uuid.uuid4())


def test_temporary_errors_are_retried_with_growing_delays(db: Session) -> None:
    job = _new_job(db, max_attempts=3)
    delays = []
    for _ in range(2):
        claim = _claimed(db, job)
        before = utc_now()
        again = jobs.fail_job(
            db, claim, code="network", message="x", retryable=True, retry_delay_seconds=10
        )
        assert again
        retry_at = jobs.get_job(db, job.id).retry_at
        assert retry_at is not None
        delays.append(round((retry_at - before).total_seconds()))
        assert jobs.claim_job(db, job.id) is None, "too early"
        jobs.postpone(db, job.id, -1)
        assert jobs.take_due_retries(db, JobQueue.CPU) == [job.id]
        assert jobs.take_due_retries(db, JobQueue.CPU) == [], "only one caller may take it"
        db.commit()
    assert delays == [10, 20]

    last = _claimed(db, job)
    assert not jobs.fail_job(
        db, last, code="network", message="x", retryable=True, retry_delay_seconds=10
    )
    assert jobs.get_job(db, job.id).status == JobStatus.FAILED


def test_permanent_errors_are_not_retried(db: Session) -> None:
    claim = _claimed(db, _new_job(db))
    jobs.fail_job(
        db, claim, code="corrupt_file", message="Broken", retryable=False, retry_delay_seconds=0
    )
    job = jobs.get_job(db, claim.id)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "corrupt_file")


def test_a_lost_job_is_rescued_and_the_old_worker_is_locked_out(db: Session) -> None:
    job = _new_job(db)
    old = _claimed(db, job)
    future = utc_now() + timedelta(seconds=1)
    assert jobs.recover_lost_jobs(db, JobQueue.GPU, stale_before=future) == 0, "other queue"
    assert jobs.recover_lost_jobs(db, JobQueue.CPU, stale_before=future) == 1
    assert jobs.take_due_retries(db, JobQueue.CPU) == [job.id]
    new = _claimed(db, job)
    assert new.attempt == 2

    # The first worker wakes up and tries to save an old result.
    assert not jobs.complete_job(db, old, {"stale": True})
    with pytest.raises(jobs.JobLostError):
        jobs.beat(db, old)
    assert jobs.get_job(db, job.id).status == JobStatus.PROCESSING


def test_a_healthy_job_is_left_alone(db: Session) -> None:
    _claimed(db, _new_job(db))
    past = utc_now() - timedelta(seconds=15)
    assert jobs.recover_lost_jobs(db, JobQueue.CPU, stale_before=past) == 0


def test_a_job_that_keeps_killing_workers_ends_as_failed(db: Session) -> None:
    claim = _claimed(db, _new_job(db, max_attempts=1))
    jobs.recover_lost_jobs(db, JobQueue.CPU, stale_before=utc_now() + timedelta(seconds=1))
    job = jobs.get_job(db, claim.id)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "worker_lost")


def test_a_cancelled_job_is_not_started_again_after_a_crash(db: Session) -> None:
    claim = _claimed(db, _new_job(db))
    jobs.request_cancel(db, claim.id)
    jobs.recover_lost_jobs(db, JobQueue.CPU, stale_before=utc_now() + timedelta(seconds=1))
    assert jobs.get_job(db, claim.id).status == JobStatus.CANCELLED
