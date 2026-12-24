"""The shape of jobs in the API."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clipforge.db.models import JobQueue, JobStatus


class JobRead(BaseModel):
    """A background job, as the web page sees it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    stage: str
    queue: JobQueue
    status: JobStatus
    progress: float = Field(description="From 0 to 1.")
    message: str
    attempt: int
    max_attempts: int
    cancel_requested: bool
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class JobList(BaseModel):
    items: list[JobRead]
    total: int


class SelfTestRequest(BaseModel):
    """Options for the self-test job."""

    model_config = ConfigDict(extra="forbid")

    queue: JobQueue = Field(default=JobQueue.CPU, description="Which worker to test.")
    duration_seconds: float = Field(default=10.0, ge=1, le=120)
