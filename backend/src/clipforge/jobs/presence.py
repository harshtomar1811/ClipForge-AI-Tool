"""How the API knows which workers are running.

Each worker writes a small note in Redis every few seconds. The note expires on
its own after 15 seconds, so a dead worker disappears without any cleanup. This
also works while the GPU worker is busy, when it could not answer a question.
"""

import json
import os
from dataclasses import dataclass

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from clipforge.core.config import Settings
from clipforge.db.models import JobQueue

EXPIRES_AFTER_SECONDS = 15


@dataclass(frozen=True, slots=True)
class WorkerInfo:
    queue: JobQueue
    process_id: int


def redis_client(settings: Settings) -> Redis:
    """A client that gives up after one second instead of hanging."""
    client: Redis = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
        decode_responses=True,
    )
    return client


def _key(queue: JobQueue) -> str:
    return f"clipforge:worker:{queue}"


def announce(client: Redis, queue: JobQueue) -> None:
    client.set(_key(queue), json.dumps({"process_id": os.getpid()}), ex=EXPIRES_AFTER_SECONDS)


def leave(client: Redis, queue: JobQueue) -> None:
    client.delete(_key(queue))


def server_run(client: Redis) -> str:
    """An ID that changes every time the Redis server starts."""
    return str(client.info("server")["run_id"])


def find_workers(client: Redis) -> dict[JobQueue, WorkerInfo]:
    """The workers that announced themselves in the last 15 seconds."""
    workers = {}
    for queue in JobQueue:
        note = client.get(_key(queue))
        if isinstance(note, str):
            workers[queue] = WorkerInfo(queue, int(json.loads(note)["process_id"]))
    return workers
