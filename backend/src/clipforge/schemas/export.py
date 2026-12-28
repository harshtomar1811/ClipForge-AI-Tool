"""The shape of edits, caption styles and exports in the API."""

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clipforge.db.models import JobStatus
from clipforge.engines.edit.styles import CaptionStyle
from clipforge.engines.edit.types import CutKind, EditChoices
from clipforge.engines.render.types import Quality
from clipforge.jobs.stages.render import RenderReport


class CutRead(BaseModel):
    """A piece that is left out, or could be."""

    key: str = Field(description="Put it into `switched` to change your mind about it.")
    kind: CutKind
    start_ms: int
    end_ms: int
    text: str
    is_on: bool
    is_rough: bool = Field(description="The words run together here, so a cut could be heard.")


class PlanRead(BaseModel):
    """What your choices mean for this clip."""

    length_ms: int = Field(description="How long the finished clip will be.")
    original_ms: int
    cuts: list[CutRead]
    caption_lines: int
    zooms: int


class SizeOption(BaseModel):
    """What a size means for this video."""

    height: Literal[1920, 3840]
    width: int
    enlarged: float = Field(description="Above 1, the original has less detail than this size.")


class VersionRead(BaseModel):
    number: int
    created_at: datetime


class RenderRead(BaseModel):
    """One export."""

    id: uuid.UUID
    clip_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    version: int
    width: int
    height: int
    frame_rate: float
    quality: Quality
    status: JobStatus
    progress: float
    message: str
    error_message: str | None
    job_id: uuid.UUID | None
    size_bytes: int | None
    duration_ms: int | None
    report: RenderReport | None
    created_at: datetime
    finished_at: datetime | None


class ClipEdit(BaseModel):
    """Everything about finishing one clip."""

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    start_ms: int
    end_ms: int
    is_framed: bool
    choices: EditChoices
    plan: PlanRead | None = Field(description="Empty until the clip has a vertical frame.")
    versions: list[VersionRead]
    sizes: list[SizeOption]
    frame_rate: float
    renders: list[RenderRead]


class PictureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choices: EditChoices
    time_ms: float = Field(ge=0, description="Counted from the start of the finished clip.")


class RenderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    height: Literal[1920, 3840] = 1920
    quality: Quality = Quality.FAST
    frame_rate: Literal["source", "30"] = "source"


class RenderRequest(RenderSettings):
    choices: EditChoices | None = Field(
        default=None, description="Saved as a new version first. Empty: your last choices."
    )
    version: int | None = Field(
        default=None, ge=1, description="Make an old version again, exactly as it was."
    )

    @model_validator(mode="after")
    def _one_of_both(self) -> Self:
        if self.choices is not None and self.version is not None:
            raise ValueError("Send choices or a version, not both")
        return self


class BatchRequest(RenderSettings):
    clip_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class BatchProblem(BaseModel):
    clip_id: uuid.UUID
    message: str


class BatchAnswer(BaseModel):
    """A clip with a problem does not stop the others."""

    renders: list[RenderRead]
    problems: list[BatchProblem]


class TemplateRead(BaseModel):
    id: str
    name: str
    is_built_in: bool
    style: CaptionStyle


class TemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=60)
    style: CaptionStyle


class TemplateChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=60)
    style: CaptionStyle | None = None
