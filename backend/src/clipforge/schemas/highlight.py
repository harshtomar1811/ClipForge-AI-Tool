"""The shape of suggested clips in the API."""

import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from clipforge.db.models import CandidateStatus
from clipforge.engines.highlights.score import Weights
from clipforge.engines.highlights.types import (
    LONGEST_MS,
    MOST_CLIPS,
    SHORTEST_MS,
    Criterion,
    Headline,
    Rating,
    Wish,
)
from clipforge.engines.speech.types import RunReport


class HighlightRequest(BaseModel):
    """What kind of clips you want."""

    model_config = ConfigDict(extra="forbid")

    min_seconds: int = Field(default=15, ge=SHORTEST_MS // 1000, le=LONGEST_MS // 1000)
    max_seconds: int = Field(default=90, ge=SHORTEST_MS // 1000, le=LONGEST_MS // 1000)
    wanted: int = Field(default=10, ge=1, le=MOST_CLIPS, description="How many clips.")
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = Field(
        default="", description="Empty: the best moments about anything."
    )

    @model_validator(mode="after")
    def _leave_room(self) -> Self:
        if self.max_seconds - self.min_seconds < 5:
            raise ValueError("The longest clip must be at least 5 seconds longer than the shortest")
        return self

    def as_wish(self) -> Wish:
        return Wish(
            min_ms=self.min_seconds * 1000,
            max_ms=self.max_seconds * 1000,
            wanted=self.wanted,
            topic=self.topic,
        )


class CriterionRead(BaseModel):
    """One of the eight questions, for the page."""

    id: Criterion
    label: str
    question: str
    weight: float = Field(description="From config/highlights.toml.")


class HighlightOptions(BaseModel):
    """What works right now."""

    model: str
    model_is_ready: bool
    problem: str = Field(description="Why only measured signals work. Empty: all is well.")
    fix: str
    can_compare_meaning: bool = Field(description="The model that finds topics is installed.")
    criteria: list[CriterionRead]


class ScoreRead(BaseModel):
    criterion: Criterion
    score: float | None = Field(description="From 0 to 1. Empty: this question does not count.")
    rating: Rating | None = Field(description="The answer of the language model, with its quote.")


class CandidateRead(BaseModel):
    id: uuid.UUID
    rank: int | None
    start_ms: int
    end_ms: int
    total: float = Field(description="From 0 to 100. It does not predict views.")
    is_judged: bool = Field(description="The language model has read this clip.")
    text: str
    reason: str
    scores: list[ScoreRead]
    headlines: list[Headline]
    status: CandidateStatus


class RunRead(BaseModel):
    """One search, and how it was done."""

    id: uuid.UUID
    created_at: datetime
    min_ms: int
    max_ms: int
    wanted: int
    topic: str
    weights: Weights
    measured_only: bool
    summary: str
    possible: int
    compared: int = Field(description="How many clips were on the short list.")
    report: RunReport
    transcript_version: int
    is_outdated: bool = Field(description="There is a newer transcript than the one used here.")


class RunSummary(BaseModel):
    id: uuid.UUID
    created_at: datetime


class HighlightsRead(BaseModel):
    run: RunRead
    runs: list[RunSummary] = Field(description="All searches of this project, newest first.")
    candidates: list[CandidateRead]


class AcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ClipRead(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID | None
    title: str
    start_ms: int = Field(description="With your changes from the editor.")
    end_ms: int
    created_at: datetime
    changed_at: datetime
    is_edited: bool = Field(description="You changed something in the editor.")
    picture: str = Field(description="The address of a small vertical picture.")
    is_framed: bool = Field(description="The vertical frame is planned.")
    parts_to_check: int = Field(description="Where ClipForge was not sure about the frame.")
