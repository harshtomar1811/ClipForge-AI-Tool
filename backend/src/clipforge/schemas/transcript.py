"""The shape of transcripts in the API."""

import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from clipforge.engines.speech.types import Filler, Language, Mark, RunReport

LanguageChoice = Literal["auto", "en", "hi", "hinglish"]
SpeakerCount = Annotated[
    int | None, Field(ge=1, le=20, description="How many people speak. Empty: find out.")
]


class TranscriptRequest(BaseModel):
    """How a transcript should be made."""

    model_config = ConfigDict(extra="forbid")

    language: LanguageChoice = "auto"
    speaker_count: SpeakerCount = None


class WordRead(BaseModel):
    text: str
    start_ms: int
    end_ms: int
    confidence: float | None = Field(description="Empty for words that you typed.")
    filler: Filler | None


class SegmentRead(BaseModel):
    id: uuid.UUID
    speaker_id: uuid.UUID | None
    start_ms: int
    end_ms: int
    text: str
    original_text: str
    is_checked: bool
    is_starred: bool
    words: list[WordRead]


class SpeakerRead(BaseModel):
    id: uuid.UUID
    position: int
    label: str
    name: str | None


class Accuracy(BaseModel):
    """Measured on the sentences that you checked. Never an estimate."""

    checked_segments: int
    checked_words: int
    wrong_words: int
    word_error_rate: float | None


class TranscriptRead(BaseModel):
    id: uuid.UUID
    version: int
    versions: list[int]
    language: Language
    duration_ms: int
    created_at: datetime
    speakers: list[SpeakerRead]
    segments: list[SegmentRead]
    marks: list[Mark]
    runs: list[RunReport]
    accuracy: Accuracy


class SegmentUpdate(BaseModel):
    """Only the fields that you send are changed."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=5000)
    speaker_id: uuid.UUID | None = None
    is_checked: bool | None = None

    @model_validator(mode="after")
    def _change_something(self) -> Self:
        if self.text is None and self.speaker_id is None and self.is_checked is None:
            raise ValueError("Send at least one change.")
        return self


class StarRequest(BaseModel):
    """Mark a moment that you would publish."""

    model_config = ConfigDict(extra="forbid")

    is_starred: bool
    through: uuid.UUID | None = Field(
        default=None, description="Another sentence. All sentences in between change too."
    )


class StarsChanged(BaseModel):
    is_starred: bool
    segment_ids: list[uuid.UUID]


class SegmentChanged(BaseModel):
    segment: SegmentRead
    accuracy: Accuracy


class SpeakerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = Field(
        description="Empty: back to Speaker A, B, C."
    )


class SpeechOptions(BaseModel):
    """Which languages work right now, for the choice on the New project page."""

    languages: list[Language] = Field(description="Languages whose model is installed.")
    can_detect_language: bool
    can_separate_speakers: bool
