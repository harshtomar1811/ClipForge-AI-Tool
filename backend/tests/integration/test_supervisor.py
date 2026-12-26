"""Runs real child processes. Only the stages are special."""

import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db.models import Job, JobQueue, JobStatus
from clipforge.db.session import session_scope
from clipforge.jobs import supervisor as supervisor_module
from clipforge.jobs.supervisor import Supervisor
from clipforge.services import jobs

# A child process that adds test stages before it starts. The application itself
# contains no test code.
CHILD_WITH_TEST_STAGES = """
import os, sys, time
from clipforge.jobs import child
from clipforge.engines.errors import EngineError
from clipforge.jobs.stages import STAGES, Stage

def noisy(params, context):
    print("this library prints to standard output")
    os.write(1, b"and so does this C library\\n")
    context.progress(0.5, "Halfway")
    return {"text": params["text"]}

def refuse(params, context):
    raise EngineError(params["code"], "Explained reason", retryable=params["retryable"])

def bug(params, context):
    return 1 / 0

def crash(params, context):
    os._exit(9)

def slow(params, context):
    from pathlib import Path
    Path(params["pid_file"]).write_text(str(os.getpid()))
    time.sleep(60)

for function in (noisy, refuse, bug, crash, slow):
    STAGES[function.__name__] = Stage(function.__name__, function)
sys.exit(child.main())
"""


@pytest.fixture
def run(
    db: Session, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., Job]:
    script = tmp_path / "child_with_test_stages.py"
    script.write_text(CHILD_WITH_TEST_STAGES, encoding="utf-8")
    monkeypatch.setattr(supervisor_module, "CHILD_COMMAND", [str(script)])

    def _run(stage: str, **params: object) -> Job:
        with session_scope() as session:
            job, _ = jobs.create_job(
                session,
                stage=stage,
                queue=JobQueue.CPU,
                params=params,
                stage_key=uuid.uuid4().hex,
                max_attempts=2,
            )
        Supervisor(settings).run(job.id)
        return jobs.get_job(db, job.id)

    return _run


def test_a_result_is_saved_and_library_output_is_ignored(run: Callable[..., Job]) -> None:
    job = run("noisy", text="हिन्दी and English")
    assert job.status == JobStatus.COMPLETED
    assert job.result == {"text": "हिन्दी and English"}


def test_a_permanent_error_fails_at_once(run: Callable[..., Job]) -> None:
    job = run("refuse", code="corrupt_file", retryable=False)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "corrupt_file")
    assert job.error_message == "Explained reason"


def test_a_temporary_error_waits_for_another_try(run: Callable[..., Job]) -> None:
    job = run("refuse", code="network", retryable=True)
    assert job.status == JobStatus.PENDING
    assert job.retry_at is not None


def test_a_bug_is_reported_and_not_repeated(run: Callable[..., Job]) -> None:
    job = run("bug")
    assert (job.status, job.error_code) == (JobStatus.FAILED, "stage_failed")
    assert "ZeroDivisionError" in (job.error_message or "")


def test_a_sudden_crash_is_noticed_and_retried(run: Callable[..., Job]) -> None:
    job = run("crash")
    assert (job.status, job.error_code) == (JobStatus.PENDING, "stage_crashed")


def test_an_unknown_stage_is_an_error(run: Callable[..., Job]) -> None:
    assert run("no_such_stage").error_code == "unknown_stage"


def test_cancel_stops_the_child_within_three_seconds(
    run: Callable[..., Job], tmp_path: Path
) -> None:
    import psutil

    pid_file = tmp_path / "pid"
    cancelled_at = 0.0

    def cancel_when_running() -> None:
        nonlocal cancelled_at
        while not pid_file.exists() or not pid_file.read_text():
            time.sleep(0.05)
        with session_scope() as session:
            job = jobs.list_jobs(session, limit=1, offset=0)[0][0]
            jobs.request_cancel(session, job.id)
        cancelled_at = time.monotonic()

    helper = threading.Thread(target=cancel_when_running)
    helper.start()
    job = run("slow", pid_file=str(pid_file))
    helper.join()
    assert time.monotonic() - cancelled_at < 3
    assert job.status == JobStatus.CANCELLED
    assert not psutil.pid_exists(int(pid_file.read_text()))


def test_a_job_that_was_already_taken_is_skipped(db: Session, settings: Settings) -> None:
    Supervisor(settings).run(uuid.uuid4())
