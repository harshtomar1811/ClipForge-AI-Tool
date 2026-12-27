"""Runs a stage from the command line, in the same child process as a worker does."""

import json
import os
import subprocess
import sys
import uuid
from typing import Any

import psutil

from clipforge.engines.errors import EngineError


def run_stage(stage: str, params: dict[str, Any], *, only_cpu: bool = False) -> dict[str, Any]:
    """Run one stage and show its progress. A fresh process means honest numbers:
    nothing from an earlier run is still in memory.
    """
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    if only_cpu:
        environment["CLIPFORGE_AI_DEVICE"] = "cpu"
    process = subprocess.Popen(
        [sys.executable, "-m", "clipforge.jobs.child"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        # Details go to the log file. Here they would hide the progress.
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
        env=environment,
    )
    assert process.stdin is not None and process.stdout is not None  # noqa: S101
    request = {
        "job_id": str(uuid.uuid4()),
        "stage": stage,
        "params": params,
        "worker_pid": os.getpid(),
        "worker_started": psutil.Process().create_time(),
    }
    process.stdin.write(json.dumps(request) + "\n")
    process.stdin.close()

    outcome: dict[str, Any] | None = None
    for line in process.stdout:
        event = json.loads(line)
        if event["type"] == "progress":
            text = f"  {event['fraction']:>4.0%}  {event['message']}"
            print(f"\r{text:<70}", end="", flush=True)
        else:
            outcome = event
    process.wait()
    print(f"\r{'':<70}\r", end="", flush=True)
    if outcome is None:
        raise EngineError("stage_crashed", f"The step stopped suddenly ({process.returncode}).")
    if outcome["type"] == "error":
        raise EngineError(outcome["code"], outcome["message"])
    result: dict[str, Any] = outcome["data"]
    return result
