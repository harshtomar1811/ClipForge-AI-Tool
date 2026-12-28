"""The shape of vertical frames in the API."""

import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clipforge.engines.speech.types import RunReport
from clipforge.engines.vision.types import Layout, Reason, Shot, Window


class PersonRead(BaseModel):
    """Somebody in this clip. The number has no meaning outside of it."""

    number: int
    name: str = Field(description='The name of the voice, or "Person 1".')
    has_voice: bool = Field(description="ClipForge knows which voice belongs to this face.")


class FaceRead(BaseModel):
    """Where one face is, a few times a second."""

    person: int
    start_ms: int
    step_ms: int
    boxes: list[tuple[float, float, float, float]] = Field(
        description="x, y, width and height, as parts of the picture."
    )
    talking: list[float] = Field(description="How likely this face speaks, from 0 to 1.")


class PartRead(BaseModel):
    """A piece of the clip with one layout."""

    id: uuid.UUID
    start_ms: int
    end_ms: int
    layout: Layout
    people: list[int]
    windows: list[Window]
    reason: Reason
    explanation: str = Field(description="The reason in words.")
    confidence: float
    needs_check: bool = Field(description="ClipForge is not sure, and nobody has looked yet.")
    is_manual: bool
    is_checked: bool
    visible: list[int] = Field(description="Who can be seen in this part.")


class CropRead(BaseModel):
    clip_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    start_ms: int
    end_ms: int
    width: int
    height: int
    created_at: datetime
    people: list[PersonRead]
    faces: list[FaceRead]
    shots: list[Shot]
    parts: list[PartRead]
    report: RunReport
    check_video_at: datetime | None = Field(description="When the check video was made.")


class PartChange(BaseModel):
    """Your layout for one part."""

    model_config = ConfigDict(extra="forbid")

    part_id: uuid.UUID
    layout: Layout
    people: list[int] = Field(default=[], max_length=6, description="For single and split.")
    x: float | None = Field(default=None, ge=0, le=1, description="For centre: the middle.")
    y: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        if self.layout == Layout.SINGLE and not self.people:
            raise ValueError("Choose who should be in the picture")
        if self.layout == Layout.SPLIT and len(set(self.people)) != 2:
            raise ValueError("A split screen needs two different people")
        return self


class CutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time_ms: int = Field(ge=0, description="Counted from the start of the video.")


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_checked: bool
