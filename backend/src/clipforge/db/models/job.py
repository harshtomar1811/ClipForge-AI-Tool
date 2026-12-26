"""Background jobs. This table, not Redis, is the truth about every job."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clipforge.db.base import Base, one_of
from clipforge.db.types import UtcDateTime, utc_now

if TYPE_CHECKING:
    from clipforge.db.models.project import Project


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


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        one_of("status", JobStatus),
        one_of("queue", JobQueue),
        CheckConstraint("progress >= 0 AND progress <= 1", name="progress_range"),
        Index("ix_jobs_queue_status", "queue", "status"),
        Index("ix_jobs_created_at", "created_at"),
        Index("ix_jobs_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Empty for the self-test, which belongs to no project.
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), default=None
    )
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

    project: Mapped["Project | None"] = relationship(back_populates="jobs")
