"""The clock for planned posts. It runs inside the CPU worker.

Every few seconds it looks for posts whose time has come, and gives them to a small group
of threads. An upload only waits for the network, so it needs no process of its own.
"""

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.exc import SQLAlchemyError

from clipforge.core.config import Settings
from clipforge.services.publishing import Publishing

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 3.0
UPLOADS_AT_ONCE = 2


class Publisher:
    def __init__(self, settings: Settings, *, interval: float = INTERVAL_SECONDS) -> None:
        self._stop = threading.Event()
        self._interval = interval
        self._publishing = Publishing(settings, should_stop=self._stop.is_set)
        self._pool = ThreadPoolExecutor(UPLOADS_AT_ONCE, thread_name_prefix="publish")
        self._busy: set[uuid.UUID] = set()
        self._guard = threading.Lock()
        self._thread = threading.Thread(target=self._loop, name="publisher", daemon=True)

    def start(self) -> None:
        self._publishing.recover()
        self._thread.start()

    def stop(self) -> None:
        """Uploads stop at the next piece, and go on after the next start."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _loop(self) -> None:
        while True:
            self.run_once()
            if self._stop.wait(self._interval):
                return

    def run_once(self) -> None:
        try:
            due = self._publishing.find_due()
        except SQLAlchemyError:
            logger.warning("Could not look for planned posts, trying again", exc_info=True)
            return
        for post_id in due:
            with self._guard:
                if post_id in self._busy:
                    continue
                self._busy.add(post_id)
            self._pool.submit(self._run, post_id)

    def _run(self, post_id: uuid.UUID) -> None:
        try:
            self._publishing.run(post_id)
        except Exception:
            logger.exception("A post could not be handled", extra={"post_id": str(post_id)})
        finally:
            with self._guard:
                self._busy.discard(post_id)
