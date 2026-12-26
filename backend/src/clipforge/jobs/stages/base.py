"""What every pipeline stage has in common.

A stage is one step of the pipeline, such as "make the preview". It is a plain
function that receives its parameters and a context, and returns plain data. It
knows nothing about Celery, Redis or the database.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from clipforge.core.config import Settings
from clipforge.storage.files import Storage


class StageContext(Protocol):
    """The tools a stage may use while it runs."""

    settings: Settings
    storage: Storage
    # A private folder for unfinished files. It is deleted when the job ends, also
    # after a cancel or a crash.
    temporary_dir: Path

    def progress(self, fraction: float, message: str = "") -> None:
        """Report progress, from 0 to 1. Cheap enough to call very often."""


StageFunction = Callable[[dict[str, Any], StageContext], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Stage:
    name: str
    run: StageFunction
