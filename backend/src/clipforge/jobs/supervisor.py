"""Runs one job in a child process and records what happens."""

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from typing import IO, Any

import psutil
from sqlalchemy.exc import OperationalError

from clipforge.core.config import Settings
from clipforge.core.logging import job_id_var, relay_child_line
from clipforge.core.processes import NO_WINDOW, kill_process_tree
from clipforge.db.session import session_scope
from clipforge.jobs.dispatch import dispatch_all
from clipforge.services import jobs as job_service
from clipforge.services.jobs import ClaimedJob, JobLostError
from clipforge.services.pipeline import Pipeline
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

_END = object()

# What the child process runs. Tests replace this to add special stages.
CHILD_COMMAND = ["-m", "clipforge.jobs.child"]


class Supervisor:
    """Takes a job, starts its stage, and watches it until the end."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = Storage(settings.data_dir)

    def run(self, job_id: uuid.UUID) -> None:
        with session_scope() as session:
            claim = job_service.claim_job(session, job_id)
        if claim is None:
            # Normal after a restart: the queue can hold a second message for the
            # same job. The first one won.
            logger.info("Job is not waiting any more, skipping it", extra={"job_id": str(job_id)})
            return

        token = job_id_var.set(str(claim.id))
        logger.info("Job started", extra={"stage": claim.stage, "attempt": claim.attempt})
        process = self._start_child(claim)
        try:
            self._watch(claim, process)
        except JobLostError:
            logger.warning("This job was deleted, or another worker took it over")
        finally:
            kill_process_tree(process.pid)
            process.wait()
            # Unfinished files disappear with the job, whatever its end was.
            self.storage.remove_job_dir(claim.id)
            job_id_var.reset(token)

    def _start_child(self, claim: ClaimedJob) -> subprocess.Popen[str]:
        process = subprocess.Popen(  # noqa: S603 - fixed command, no shell
            [sys.executable, *CHILD_COMMAND],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"},
            creationflags=NO_WINDOW,
        )
        assert process.stdin is not None  # noqa: S101
        request = {
            "job_id": str(claim.id),
            "stage": claim.stage,
            "params": claim.params,
            "worker_pid": os.getpid(),
            "worker_started": psutil.Process().create_time(),
        }
        try:
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.close()
        except OSError:
            # The child ended before reading. The watch loop reports the crash.
            logger.warning("The stage process ended before it started working")
        return process

    def _watch(self, claim: ClaimedJob, process: subprocess.Popen[str]) -> None:
        events: queue.Queue[Any] = queue.Queue()
        last_lines: deque[str] = deque(maxlen=15)
        readers = [
            threading.Thread(target=_read_events, args=(process.stdout, events), daemon=True),
            threading.Thread(target=_read_log, args=(process.stderr, last_lines), daemon=True),
        ]
        for reader in readers:
            reader.start()

        progress: dict[str, Any] = {}
        outcome: dict[str, Any] | None = None
        next_beat = 0.0
        while True:
            try:
                event = events.get(timeout=0.2)
            except queue.Empty:
                event = None
            if event is _END:
                break
            if event is not None:
                if event.get("type") == "progress":
                    progress = event
                elif event.get("type") in ("result", "error"):
                    outcome = event

            if time.monotonic() >= next_beat:
                next_beat = time.monotonic() + self.settings.job_heartbeat_seconds
                if self._beat(claim, progress):
                    kill_process_tree(process.pid)
                    with session_scope() as session:
                        job_service.cancel_running_job(session, claim)
                    logger.info("Job cancelled")
                    return

        process.wait(timeout=30)
        for reader in readers:
            reader.join(timeout=2)
        self._finish(claim, outcome, process.returncode, list(last_lines))

    def _beat(self, claim: ClaimedJob, progress: dict[str, Any]) -> bool:
        """Save progress. Returns True if the job should be cancelled."""
        try:
            with session_scope() as session:
                return job_service.beat(
                    session,
                    claim,
                    progress=progress.get("fraction"),
                    message=progress.get("message"),
                )
        except OperationalError:
            # A busy database is not a reason to throw away an hour of work.
            logger.warning("Could not save progress, trying again shortly")
            return False

    def _finish(
        self,
        claim: ClaimedJob,
        outcome: dict[str, Any] | None,
        exit_code: int,
        last_lines: list[str],
    ) -> None:
        if outcome is not None and outcome["type"] == "result":
            self._save_result(claim, outcome["data"])
        elif outcome is not None:
            self._save_failure(
                claim, outcome["code"], outcome["message"], retryable=bool(outcome["retryable"])
            )
        else:
            # No result and no error means the process was killed or crashed, for
            # example because memory ran out. Another try may work.
            logger.error("Stage crashed", extra={"exit_code": exit_code, "output": last_lines})
            self._save_failure(
                claim,
                "stage_crashed",
                f"The stage stopped suddenly (exit code {exit_code}).",
                retryable=True,
            )

    def _save_result(self, claim: ClaimedJob, result: dict[str, Any]) -> None:
        """Save the result and create the next jobs, both or neither."""
        pipeline = Pipeline(self.settings)
        try:
            with session_scope() as session:
                if not job_service.complete_job(session, claim, result):
                    logger.warning("The result came too late and was ignored")
                    return
                next_jobs = pipeline.finish_step(session, claim.id, claim.stage, result)
        except OperationalError:
            raise  # The database is busy. The job is rescued and runs again.
        except Exception:
            logger.exception("The result could not be saved")
            self._save_failure(
                claim, "bad_result", "The result of this step was not usable.", retryable=False
            )
            return
        logger.info("Job finished", extra={"next": [job.stage for job in next_jobs]})
        dispatch_all(next_jobs)

    def _save_failure(self, claim: ClaimedJob, code: str, message: str, *, retryable: bool) -> None:
        with session_scope() as session:
            again = job_service.fail_job(
                session,
                claim,
                code=code,
                message=message,
                retryable=retryable,
                retry_delay_seconds=self.settings.job_retry_delay_seconds,
            )
        logger.warning("Job failed", extra={"code": code, "will_retry": again})


def _read_events(stream: IO[str], events: "queue.Queue[Any]") -> None:
    for line in stream:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            logger.warning("Ignored an unreadable line from the stage", extra={"line": line[:200]})
            continue
        if isinstance(event, dict):
            events.put(event)
    events.put(_END)


def _read_log(stream: IO[str], last_lines: deque[str]) -> None:
    # Reading all the time also matters for safety: a full pipe would freeze the
    # child process.
    for line in stream:
        if text := line.rstrip():
            last_lines.append(text)
            relay_child_line(logger, text)
