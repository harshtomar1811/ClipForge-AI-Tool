"""The shape of projects in the API."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from clipforge.db.models import JobStatus, SourceType
from clipforge.schemas.highlight import HighlightRequest
from clipforge.schemas.job import JobRead
from clipforge.schemas.media import AssetRead
from clipforge.schemas.transcript import LanguageChoice, SpeakerCount, SpeechOptions

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ProjectStatus(StrEnum):
    PROCESSING = "processing"
    FAILED = "failed"
    CANCELLED = "cancelled"
    READY = "ready"


class StepRead(BaseModel):
    """One step of preparing a video."""

    stage: str
    label: str
    # None: not started, because it waits for another step.
    status: JobStatus | None
    progress: float


class ProjectRead(BaseModel):
    id: uuid.UUID
    title: str
    status: ProjectStatus
    progress: float = Field(description="Of all steps together, from 0 to 1.")
    source_type: SourceType
    source_name: str
    created_at: datetime
    duration_ms: int | None
    width: int | None
    height: int | None
    size_bytes: int = Field(description="The video and its working files, without exports.")
    thumbnail_id: uuid.UUID | None
    preview_id: uuid.UUID | None
    error_message: str | None
    language: str | None = Field(description="The chosen language, or auto. Empty: none yet.")
    speaker_count: int | None
    has_transcript: bool
    clips: int = Field(description="Clips you accepted.")


class ProjectDetail(ProjectRead):
    steps: list[StepRead]
    assets: list[AssetRead]
    jobs: list[JobRead]


class ProjectList(BaseModel):
    items: list[ProjectRead]
    total: int


class ProjectSummary(BaseModel):
    projects: int
    processing: int
    video_ms: int
    clips: int = Field(description="Clips you accepted.")
    exports: int = Field(description="Finished files.")
    used_bytes: int = Field(description="All files of all projects, also the exports.")
    quota_bytes: int


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title


class LinkImport(BaseModel):
    """A pasted link."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2000)
    title: str = Field(default="", max_length=200)
    max_height: Literal[720, 1080, 1440, 2160] = 1080
    rights_confirmed: Literal[True] = Field(
        description="You own this video, or you have permission to use it."
    )
    allow_duplicate: bool = False
    language: LanguageChoice = "auto"
    speaker_count: SpeakerCount = None
    find_clips: HighlightRequest | None = Field(
        default=None, description="Look for clips as soon as the transcript is ready."
    )


class SourceOptions(BaseModel):
    """What the New Project page needs to know before it sends anything."""

    max_upload_bytes: int
    available_bytes: int = Field(description="Free disk space that ClipForge may use.")
    extensions: list[str]
    youtube_links_enabled: bool
    speech: SpeechOptions
