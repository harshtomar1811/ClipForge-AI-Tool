"""What every pipeline stage has in common.

A stage is one step of the pipeline, such as "transcribe". It is a plain
function that receives its parameters and a context, and returns plain data. It
knows nothing about Celery, Redis or the database.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


class StageError(Exception):
    """A stage failed for a reason we can explain.

    Set `retryable` only if trying again could work, for example after a network
    timeout. A broken video file stays broken.
    """

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class StageContext(Protocol):
    """The tools a stage may use while it runs."""

    def progress(self, fraction: float, message: str = "") -> None:
        """Report progress, from 0 to 1. Cheap enough to call very often."""


StageFunction = Callable[[dict[str, Any], StageContext], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Stage:
    name: str
    run: StageFunction
