"""A small background thread inside each worker.

Every few seconds it announces the worker, rescues jobs from workers that died,
and sends jobs whose retry time has come.
"""

import logging
import threading
import time
from datetime import timedelta

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from clipforge.core.config import Settings
from clipforge.core.errors import QueueUnavailableError
from clipforge.db.models import JobQueue
from clipforge.db.session import session_scope
from clipforge.db.types import utc_now
from clipforge.jobs import presence
from clipforge.jobs.dispatch import dispatch
from clipforge.services import jobs as job_service
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 3.0
# Repairs rare cases where a message was lost although Redis kept running.
RESEND_EVERY_SECONDS = 300.0


class Maintenance:
    def __init__(self, settings: Settings, queue: JobQueue) -> None:
        self.settings = settings
        self.queue = queue
        self._storage = Storage(settings.data_dir)
        self._redis = presence.redis_client(settings)
        self._redis_run: str | None = None
        self._next_resend = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="maintenance", daemon=True)

    def start(self) -> None:
        if self.queue == JobQueue.CPU:
            with session_scope() as session:
                self._storage.clean_temporary_files(job_service.active_job_ids(session))
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        try:
            presence.leave(self._redis, self.queue)
        except RedisError:
            logger.debug("Redis is already gone")

    def _loop(self) -> None:
        while True:
            self.run_once()
            if self._stop.wait(INTERVAL_SECONDS):
                return

    def run_once(self) -> None:
        """One round. Problems are logged, because the next round tries again."""
        try:
            presence.announce(self._redis, self.queue)
            redis_run = presence.server_run(self._redis)
        except RedisError:
            logger.warning("Redis did not answer. Is Docker Desktop running?")
            redis_run = None
        if self.queue == JobQueue.CPU:
            self._storage.finish_deletions()
        try:
            self.rescue_jobs()
            # A different run means first contact, or a restart that may have
            # emptied the queue.
            restarted = redis_run != self._redis_run
            if redis_run and (restarted or time.monotonic() >= self._next_resend):
                self.resend_waiting()
                self._redis_run = redis_run
                self._next_resend = time.monotonic() + RESEND_EVERY_SECONDS
        except (SQLAlchemyError, QueueUnavailableError):
            logger.warning("Could not check the jobs, trying again shortly", exc_info=True)

    def rescue_jobs(self) -> None:
        stale_before = utc_now() - timedelta(seconds=self.settings.job_stale_after_seconds)
        with session_scope() as session:
            recovered = job_service.recover_lost_jobs(
                session, self.queue, stale_before=stale_before
            )
        if recovered:
            logger.warning("Rescued jobs from a stopped worker", extra={"count": recovered})

        with session_scope() as session:
            due = job_service.take_due_retries(session, self.queue)
        for job_id in due:
            try:
                dispatch(job_id, self.queue)
            except QueueUnavailableError:
                with session_scope() as session:
                    job_service.postpone(session, job_id, self.settings.job_retry_delay_seconds)

    def resend_waiting(self) -> None:
        """Queue every waiting job again.

        This repairs the queue if Redis lost its data. A second message for the
        same job does no harm, because only one worker can claim a job.
        """
        with session_scope() as session:
            waiting = job_service.waiting_jobs(session, self.queue)
        for job_id in waiting:
            dispatch(job_id, self.queue)
