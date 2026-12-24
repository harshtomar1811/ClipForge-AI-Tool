"""Sends jobs to the queue, and says clearly when that is not possible."""

import logging
import uuid

from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from clipforge.core.config import get_settings
from clipforge.core.errors import QueueUnavailableError
from clipforge.jobs.celery_app import send_job
from clipforge.jobs.presence import redis_client

logger = logging.getLogger(__name__)


def dispatch(job_id: uuid.UUID, queue: str) -> None:
    """Send a job to the queue, or raise QueueUnavailableError."""
    try:
        # Celery tries several times for about six seconds before it gives up. A
        # quick question first gives you the answer at once.
        with redis_client(get_settings()) as client:
            client.ping()
        send_job(job_id, queue)
    except (OperationalError, RedisError, OSError) as error:
        logger.warning("The queue did not answer", extra={"reason": str(error)})
        raise QueueUnavailableError(
            "The job queue is not running. Start Docker Desktop, then run: .\\clipforge start",
            details={"job_id": str(job_id)},
        ) from error
