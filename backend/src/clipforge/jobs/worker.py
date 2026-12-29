"""Starts a worker: `python -m clipforge.jobs.worker gpu` (or cpu)."""

import argparse
import logging
import sys
from dataclasses import dataclass
from typing import Any

from celery import signals

from clipforge.core.config import get_settings
from clipforge.core.logging import configure_logging
from clipforge.db.models import JobQueue
from clipforge.jobs.celery_app import celery_app
from clipforge.jobs.maintenance import Maintenance
from clipforge.jobs.publisher import Publisher
from clipforge.jobs.supervisor import Supervisor

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Profile:
    pool: str
    concurrency: int


# Celery's default pool is unreliable on Windows, so each worker names one that
# works. Jobs run in child processes, so threads here only wait and watch.
PROFILES = {
    # One job at a time, because two AI models do not fit in 6 GB of GPU memory.
    JobQueue.GPU: Profile(pool="solo", concurrency=1),
    JobQueue.CPU: Profile(pool="threads", concurrency=2),
}

_supervisor: Supervisor | None = None


def current_supervisor() -> Supervisor:
    if _supervisor is None:
        raise RuntimeError("Start workers with: python -m clipforge.jobs.worker gpu")
    return _supervisor


def main(arguments: list[str] | None = None) -> None:
    global _supervisor
    parser = argparse.ArgumentParser(description="Run a ClipForge worker.")
    parser.add_argument("queue", choices=[queue.value for queue in JobQueue])
    queue = JobQueue(parser.parse_args(arguments).queue)

    settings = get_settings()
    process_name = f"worker-{queue}"
    configure_logging(settings, process_name)
    _supervisor = Supervisor(settings)
    maintenance = Maintenance(settings, queue)
    # Planned posts have exactly one clock, in the worker that is never busy for long.
    publisher = Publisher(settings) if queue == JobQueue.CPU else None

    # Celery calls these at the right moment. `weak=False` keeps them alive.
    def on_logging(**_: Any) -> None:
        """Having a receiver here stops Celery from replacing our logging."""

    def on_ready(**_: Any) -> None:
        logger.info("Worker is ready", extra={"queue": queue.value})
        maintenance.start()
        if publisher is not None:
            publisher.start()

    def on_shutdown(**_: Any) -> None:
        if publisher is not None:
            publisher.stop()
        maintenance.stop()

    signals.setup_logging.connect(on_logging, weak=False)
    signals.worker_ready.connect(on_ready, weak=False)
    signals.worker_shutting_down.connect(on_shutdown, weak=False)

    profile = PROFILES[queue]
    celery_app.worker_main(
        [
            "--quiet",
            "worker",
            f"--queues={queue.value}",
            f"--pool={profile.pool}",
            f"--concurrency={profile.concurrency}",
            f"--hostname={process_name}@%h",
            f"--loglevel={settings.log_level}",
            "--without-gossip",
            "--without-mingle",
            "--without-heartbeat",
        ]
    )


if __name__ == "__main__":
    # Run through the importable module. Otherwise Python would keep two copies
    # of this file, and the Celery task would look in the wrong one.
    from clipforge.jobs import worker

    worker.main(sys.argv[1:])
