"""Celery settings and the single Celery task.

Celery only carries a job ID from the API to a worker. Everything about the job
is in the database, so there is one task for all stages.
"""

import uuid
from typing import Any

from celery import Celery

from clipforge.core.config import get_settings
from clipforge.db.models import JobQueue

RUN_JOB = "clipforge.run_job"

celery_app = Celery("clipforge", broker=get_settings().redis_url)
celery_app.conf.update(
    # The database keeps results. Celery does not have to.
    task_ignore_result=True,
    # Confirm a message only after the job ends, and hold one message at a time.
    # A second worker can then take the others.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # Redis sends an unconfirmed message again after this time. The default of
    # one hour is shorter than a long transcription or render.
    broker_transport_options={"visibility_timeout": 12 * 60 * 60, "socket_connect_timeout": 2},
    # Keep waiting for Redis instead of giving up.
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=None,
    task_default_queue=JobQueue.CPU.value,
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    # Logging is set up in worker.py.
    worker_hijack_root_logger=False,
    worker_redirect_stdouts=False,
)


@celery_app.task(name=RUN_JOB)  # type: ignore[untyped-decorator]
def run_job(job_id: str) -> None:
    """Run one job. Called by Celery inside a worker."""
    from clipforge.jobs.worker import current_supervisor

    current_supervisor().run(uuid.UUID(job_id))


def send_job(job_id: uuid.UUID, queue: str) -> None:
    """Put a job on its queue. Raises an error if Redis does not answer."""
    options: dict[str, Any] = {"queue": queue, "retry": False}
    celery_app.send_task(RUN_JOB, args=[str(job_id)], **options)
