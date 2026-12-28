"""The plain data that the search for clips takes and returns."""

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clipforge.engines.speech.types import Language, RunReport, Span

# The limits of what you can ask for.
SHORTEST_MS, LONGEST_MS = 5_000, 180_000
MOST_CLIPS = 30


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True)


class Criterion(StrEnum):
    """The eight questions behind every score."""

    HOOK = "hook"
    COMPLETENESS = "completeness"
    INFORMATION = "information"
    STANDALONE = "standalone"
    EMOTION = "emotion"
    ENDING = "ending"
    CLARITY = "clarity"
    RELEVANCE = "relevance"


class Sentence(Span):
    text: str
    speaker: int | None
    # How sure the speech model was, from 0 to 1.
    confidence: float
    # Ends with a full stop or a long pause. Only here may a clip end.
    is_end: bool
    # When the word before ends, and when the word after begins.
    before_ms: int
    after_ms: int


class Story(_Data):
    """The transcript, with your corrections, as the search reads it."""

    language: Language
    duration_ms: int
    sentences: list[Sentence]


class Wish(_Data):
    """What you asked for."""

    min_ms: int = Field(default=15_000, ge=SHORTEST_MS, le=LONGEST_MS)
    max_ms: int = Field(default=90_000, ge=SHORTEST_MS, le=LONGEST_MS)
    wanted: int = Field(default=10, ge=1, le=MOST_CLIPS)
    # Empty: the best moments about anything.
    topic: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _leave_room(self) -> Self:
        if self.max_ms - self.min_ms < 5_000:
            raise ValueError("The longest clip must be at least 5 seconds longer than the shortest")
        return self


class Rating(_Data):
    """One answer of the language model, with the words that support it."""

    rating: int
    quote: str


class Headline(_Data):
    text: str
    # "speaker": said in the clip, word for word. "model": written, then checked.
    source: Literal["model", "speaker"]


class Candidate(Span):
    """A possible clip that made it to the short list."""

    first: int
    last: int
    text: str
    reason: str
    # From 0 to 1, without the language model.
    measured: dict[Criterion, float]
    ratings: dict[Criterion, Rating] = Field(default_factory=dict)
    headlines: list[Headline] = Field(default_factory=list)
    # Other candidates that say nearly the same.
    twins: list[int] = Field(default_factory=list)

    @property
    def is_judged(self) -> bool:
        return bool(self.ratings)


class HighlightsFile(_Data):
    candidates: list[Candidate]
    # None: the language model was not used.
    prompt_version: str | None
    summary: str
    # How many clips were possible before the short list.
    possible: int
    run: RunReport
