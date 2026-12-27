"""The plain data that speech engines take and return.

These shapes are the contract. An engine can be replaced by another one as long
as it returns the same shapes. All times are whole milliseconds from the start of
the video, so they never collect rounding errors.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Language(StrEnum):
    """The languages ClipForge writes. Hinglish means Hindi in Roman letters."""

    ENGLISH = "en"
    HINDI = "hi"
    HINGLISH = "hinglish"


class Filler(StrEnum):
    # "um": carries no meaning.
    SOUND = "sound"
    # "basically": sometimes a habit, sometimes part of the message.
    WORD = "word"


class MarkKind(StrEnum):
    SILENCE = "silence"
    # Somebody speaks, but no words were written. Often a quiet "um".
    UNCLEAR = "unclear"


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True)


class Span(_Data):
    """A piece of time."""

    start_ms: int
    end_ms: int

    @property
    def length_ms(self) -> int:
        return self.end_ms - self.start_ms

    def overlap_ms(self, start_ms: int, end_ms: int) -> int:
        return max(0, min(self.end_ms, end_ms) - max(self.start_ms, start_ms))


class Word(Span):
    text: str
    # How sure the model was, from 0 to 1.
    confidence: float


class Turn(Span):
    """One person speaks without a longer break."""

    speaker: int


class Mark(Span):
    kind: MarkKind


class TranscriptWord(Word):
    filler: Filler | None = None


class Segment(Span):
    """About one sentence, spoken by one person."""

    speaker: int | None
    text: str
    confidence: float
    words: list[TranscriptWord]


class RunReport(_Data):
    """How a model ran. Shown on the page, so slow or unusual runs are visible."""

    model: str
    device: str
    seconds: float
    # The highest use of graphics memory, minus what other programs already used.
    gpu_memory_mb: int | None = None
    # For example: "The graphics card ran out of memory, so the processor was used."
    notes: list[str] = []


class WordsFile(_Data):
    """What the transcription step hands to the next step."""

    language: Language
    # Only when the language was found automatically.
    language_scores: dict[str, float] = {}
    words: list[Word]
    speech: list[Span]
    duration_ms: int
    run: RunReport


class SpeakersFile(_Data):
    turns: list[Turn]
    run: RunReport


class TranscriptFile(_Data):
    language: Language
    duration_ms: int
    speakers: int
    segments: list[Segment]
    marks: list[Mark]
    runs: list[RunReport]
