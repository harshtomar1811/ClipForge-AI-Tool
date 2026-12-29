"""The shape of edits, caption styles and exports in the API."""

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clipforge.db.models import JobStatus
from clipforge.engines.edit.styles import CaptionStyle, FontName
from clipforge.engines.edit.types import CutKind, EditChoices, Zoom
from clipforge.engines.render.types import Quality
from clipforge.engines.vision.types import Part
from clipforge.jobs.stages.render import RenderReport
from clipforge.schemas.framing import PartSnapshot


class CutRead(BaseModel):
    """A piece that is left out, or could be."""

    key: str = Field(description="Put it into `switched` to change your mind about it.")
    kind: CutKind
    start_ms: int
    end_ms: int
    text: str
    is_on: bool
    is_rough: bool = Field(description="The words run together here, so a cut could be heard.")


class PieceRead(BaseModel):
    """A piece of the video that stays."""

    start_ms: float = Field(description="In the original video.")
    end_ms: float
    at_ms: float = Field(description="When it begins in the finished clip.")


class ShownWordRead(BaseModel):
    text: str
    start_ms: float = Field(description="In the finished clip.")
    end_ms: float
    is_strong: bool


class CaptionLineRead(BaseModel):
    """Words that are visible together, in one or two rows."""

    rows: list[list[ShownWordRead]]
    start_ms: float
    end_ms: float
    scale: float = Field(description="Below 1, the text had to become smaller to fit.")
    position: float | None = Field(
        description="The lower edge, as a part of the height. Empty: in the middle."
    )


class HeadlineRead(BaseModel):
    """The headline as it is drawn. Sizes are parts of the height."""

    rows: list[str]
    font: FontName
    size: float
    top: float
    space: float
    colour: str
    plate_colour: str
    end_ms: float


class PlanRead(BaseModel):
    """What your choices mean for this clip: everything that the preview draws."""

    start_ms: int
    end_ms: int
    length_ms: int = Field(description="How long the finished clip will be.")
    original_ms: int
    cuts: list[CutRead]
    pieces: list[PieceRead]
    parts: list[Part]
    zooms: list[Zoom]
    style: CaptionStyle | None
    captions: list[CaptionLineRead]
    headline: HeadlineRead | None


class SizeOption(BaseModel):
    """What a size means for this video."""

    height: Literal[1920, 3840]
    width: int
    enlarged: float = Field(description="Above 1, the original has less detail than this size.")


class VersionRead(BaseModel):
    number: int
    created_at: datetime
    is_exported: bool = Field(description="A finished file was made from it.")


class VersionDetail(VersionRead):
    choices: EditChoices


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
    start_ms: int = Field(description="As you accepted it. Your choices can differ.")
    end_ms: int
    is_framed: bool
    framed_start_ms: int | None = Field(description="Where the vertical frame begins.")
    framed_end_ms: int | None
    video_ms: int = Field(description="The length of the whole video.")
    width: int
    height: int
    preview_id: uuid.UUID | None
    headlines: list[str] = Field(description="Suggestions from the search for clips.")
    choices: EditChoices
    revision: int = Field(description="Send it back when you save. 0: never saved.")
    saved_at: datetime | None
    plan: PlanRead | None = Field(description="Empty until the clip has a vertical frame.")
    versions: list[VersionRead]
    sizes: list[SizeOption]
    frame_rate: float
    renders: list[RenderRead]


class DraftSave(BaseModel):
    """What the editor saves by itself."""

    model_config = ConfigDict(extra="forbid")

    choices: EditChoices
    revision: int = Field(ge=0, description="The last one that this page knows.")
    editor: str = Field(min_length=1, max_length=64, description="A name for this open page.")
    parts: list[PartSnapshot] | None = Field(
        default=None, max_length=500, description="Older layouts, to undo a change of the frame."
    )


class DraftSaved(BaseModel):
    revision: int
    saved_at: datetime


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
