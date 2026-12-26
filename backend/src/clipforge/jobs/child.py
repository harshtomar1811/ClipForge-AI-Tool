"""The child process that runs one stage.

The worker starts it with `python -m clipforge.jobs.child`, sends one JSON line
to its standard input, and reads JSON lines from its standard output:

    {"type": "progress", "fraction": 0.4, "message": "..."}
    {"type": "result", "data": {...}}
    {"type": "error", "code": "...", "message": "...", "retryable": false}

Why a separate process? When it ends, Windows takes back all of its memory,
including GPU memory. It can also be stopped at any moment without harming the
worker.
"""

import json
import logging
import os
import signal
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, TextIO

import psutil

from clipforge.core.config import Settings, get_settings
from clipforge.core.logging import configure_child_logging, job_id_var
from clipforge.core.processes import kill_process_tree
from clipforge.engines.errors import EngineError
from clipforge.jobs.stages import STAGES
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)


class ChildContext:
    """What a stage gets to work with. Sends its events to the worker."""

    def __init__(self, channel: TextIO, settings: Settings, job_id: uuid.UUID) -> None:
        self.settings = settings
        self.storage = Storage(settings.data_dir)
        self.temporary_dir = self.storage.job_dir(job_id)
        self._channel = channel
        self._lock = threading.Lock()
        self._last_progress = 0.0

    def send(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._channel.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
            self._channel.flush()

    def progress(self, fraction: float, message: str = "") -> None:
        # A stage may report thousands of times. Ten times a second is plenty.
        now = time.monotonic()
        if fraction < 1 and now - self._last_progress < 0.1:
            return
        self._last_progress = now
        self.send({"type": "progress", "fraction": fraction, "message": message})


def _reserve_output() -> TextIO:
    """Keep standard output for events only.

    Some libraries print to standard output. After this, their text goes to
    standard error, which the worker writes to the log.
    """
    channel = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    return channel


def _stop_when_worker_dies(worker_pid: int, worker_started: float) -> None:
    """End this process if the worker disappears, so no job runs unsupervised.

    This checks the process list instead of waiting for standard input to close.
    On Windows, a thread that waits on standard input can block other libraries
    from loading.
    """
    while True:
        try:
            # Windows reuses process IDs, so the start time must match as well.
            alive = psutil.Process(worker_pid).create_time() == worker_started
        except psutil.NoSuchProcess:
            alive = False
        if not alive:
            logger.warning("The worker is gone. Stopping this stage.")
            for child in psutil.Process().children():
                kill_process_tree(child.pid)
            os._exit(75)
        time.sleep(1)


def main() -> int:
    channel = _reserve_output()
    request = json.loads(sys.stdin.readline())
    # Ctrl+C reaches every process in the terminal. The worker decides when a
    # stage stops, so the stage itself ignores it.
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    settings = get_settings()
    configure_child_logging(settings)
    job_id_var.set(request["job_id"])
    context = ChildContext(channel, settings, uuid.UUID(request["job_id"]))
    threading.Thread(
        target=_stop_when_worker_dies,
        args=(request["worker_pid"], request["worker_started"]),
        daemon=True,
    ).start()

    stage = STAGES.get(request["stage"])
    try:
        if stage is None:
            raise EngineError("unknown_stage", f"There is no stage named {request['stage']!r}.")
        # Something may be left from an attempt that crashed.
        context.storage.remove_job_dir(uuid.UUID(request["job_id"]))
        context.temporary_dir.mkdir(parents=True)
        result = stage.run(request["params"], context)
    except EngineError as error:
        logger.warning("Stage failed: %s", error.message, extra={"code": error.code})
        context.send(
            {
                "type": "error",
                "code": error.code,
                "message": error.message,
                "retryable": error.retryable,
            }
        )
        return 1
    except PermissionError as error:
        # On Windows a file cannot be replaced while a player or virus scanner has
        # it open. That usually ends within seconds.
        logger.warning("A file is in use", exc_info=True)
        name = Path(error.filename or "A file").name
        context.send(
            {
                "type": "error",
                "code": "file_in_use",
                "message": f"{name} is open in another program.",
                "retryable": True,
            }
        )
        return 1
    except Exception as error:
        logger.exception("Stage failed unexpectedly")
        context.send(
            {
                "type": "error",
                "code": "stage_failed",
                "message": f"{type(error).__name__}: {error}",
                "retryable": False,
            }
        )
        return 1
    context.send({"type": "result", "data": result})
    return 0


if __name__ == "__main__":
    sys.exit(main())
