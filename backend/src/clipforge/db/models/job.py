"""Background jobs. This table, not Redis, is the truth about every job."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, Float, Index, Integer, String, Text, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from clipforge.db.base import Base
from clipforge.db.types import UtcDateTime, utc_now


class JobStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobQueue(StrEnum):
    """Which worker runs the job."""

    GPU = "gpu"
    CPU = "cpu"


def _one_of(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(str(value)) for value in values)})"


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(_one_of("status", JobStatus), name="status_valid"),
        CheckConstraint(_one_of("queue", JobQueue), name="queue_valid"),
        CheckConstraint("progress >= 0 AND progress <= 1", name="progress_range"),
        Index("ix_jobs_queue_status", "queue", "status"),
        Index("ix_jobs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    stage: Mapped[str] = mapped_column(String(64))
    queue: Mapped[str] = mapped_column(String(16))
    # Fingerprint of the stage and its inputs. Unique, so the same work can
    # never be stored twice.
    stage_key: Mapped[str] = mapped_column(String(128), unique=True)

    status: Mapped[str] = mapped_column(String(16), default=JobStatus.PENDING)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(String(300), default="")

    # Goes up by one each time a worker takes the job. It also protects results:
    # a worker may only write while its own attempt number is the current one.
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    cancel_requested: Mapped[bool] = mapped_column(default=False, server_default=false())

    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(default=None)
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    error_message: Mapped[str | None] = mapped_column(Text, default=None)

    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # The worker updates this every second. An old value means the worker died.
    heartbeat_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # Set while a pending job waits to be sent to the queue again.
    retry_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
