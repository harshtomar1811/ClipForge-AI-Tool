"""The self-test: a real job that only counts to 100.

It travels the same road as every later stage (API, database, queue, worker,
child process, progress, result), so if it works, that road works.
"""

import os
import platform
import time
from typing import Any

from clipforge.jobs.stages.base import Stage, StageContext

STEPS = 100


def run(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    duration = float(params["duration_seconds"])
    for step in range(1, STEPS + 1):
        time.sleep(duration / STEPS)
        context.progress(step / STEPS, f"Counted to {step} of {STEPS}")
    return {"steps": STEPS, "process_id": os.getpid(), "python": platform.python_version()}


STAGE = Stage(name="self_test", run=run)
