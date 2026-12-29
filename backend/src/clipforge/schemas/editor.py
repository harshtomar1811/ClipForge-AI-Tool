"""What the editor shows around a clip, and what it can choose from."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from clipforge.engines.edit.styles import FontName
from clipforge.engines.speech.types import Filler
from clipforge.schemas.export import RenderRead


class TimelineWord(BaseModel):
    text: str
    start_ms: int
    end_ms: int
    filler: Filler | None


class TimelineSentence(BaseModel):
    id: uuid.UUID
    speaker: str | None = Field(description="The name of the voice, if it is known.")
    text: str
    words: list[TimelineWord]


class TimelineRead(BaseModel):
    """The surroundings of a clip, also a little before and after it."""

    start_ms: int
    end_ms: int
    video_ms: int
    sentences: list[TimelineSentence]
    step_ms: int = Field(description="The time between two peaks.")
    peaks: list[int] = Field(description="The highest point of the wave, from 0 to 100.")
    camera_cuts: list[int]


class FontRead(BaseModel):
    name: FontName
    label: str
    address: str
    ascent: float = Field(description="For a letter size of 1.")
    descent: float


class ColourRead(BaseModel):
    name: str
    value: str


class LimitRead(BaseModel):
    smallest: float
    largest: float


class CaptionOptions(BaseModel):
    """What captions can look like. Sizes and places are parts of the height."""

    fonts: list[FontRead]
    colours: list[ColourRead]
    size: LimitRead
    position: LimitRead
    outline: LimitRead
    most_words: LimitRead


class RecentClip(BaseModel):
    """A clip on the dashboard."""

    id: uuid.UUID
    project_id: uuid.UUID
    project_title: str
    title: str
    length_ms: int
    is_framed: bool
    is_edited: bool
    changed_at: datetime
    picture: str
    render: RenderRead | None = Field(description="The newest finished file.")
