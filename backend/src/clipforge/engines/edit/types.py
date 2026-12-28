"""The edit plan: every decision about one finished clip, as plain data.

The plan holds everything a render needs besides the video itself, also the words and the
style of the captions. So the same plan always gives the same clip, even if you correct
the transcript or change a style later. Times are whole milliseconds of the original video.
Only `timemap.py` turns them into times of the finished clip.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from clipforge.engines.edit.styles import CaptionStyle
from clipforge.engines.speech.types import Span
from clipforge.engines.vision.types import Part


class CutKind(StrEnum):
    """Why a piece could be left out."""

    # Nobody speaks for a long time.
    SILENCE = "silence"
    # "um"
    SOUND = "sound"
    # "basically". Only suggested: it can be part of the message.
    WORD = "word"
    # Somebody speaks, but the transcript has no words. Only suggested.
    UNCLEAR = "unclear"


class Cut(Span):
    """A piece that is left out, or could be."""

    kind: CutKind
    text: str = ""
    is_on: bool = True
    # No quiet moment was found beside it, so the cut could be heard.
    is_rough: bool = False

    @property
    def key(self) -> str:
        """Finds the same cut again after the plan was made anew."""
        return f"{self.kind.value}:{self.start_ms}"


class PlanWord(Span):
    text: str
    speaker: int | None = None
    # Important words can have a second colour.
    is_strong: bool = False


class Zoom(Span):
    """The picture comes slowly closer until `end_ms`, and stays until `until_ms`."""

    until_ms: int
    factor: float = Field(gt=1, le=1.3)


class Headline(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    # How long it stays, from the beginning of the clip. 0: until the end.
    seconds: float = Field(default=3.0, ge=0)


class EditPlan(Span):
    # The size of the original video. Windows are parts of it.
    width: int
    height: int
    parts: list[Part] = Field(min_length=1)
    cuts: list[Cut] = Field(default_factory=list)
    words: list[PlanWord] = Field(default_factory=list)
    # None: no captions.
    captions: CaptionStyle | None = None
    headline: Headline | None = None
    zooms: list[Zoom] = Field(default_factory=list)
    # How loud the clip should be, in LUFS. None: as it is.
    loudness: float | None = -14.0

    def part_at(self, time_ms: float) -> Part:
        """The layout at a moment. A picture may lie just before the time of its cut."""
        return next((p for p in self.parts if time_ms + 0.999 < p.end_ms), self.parts[-1])


class EditChoices(BaseModel):
    """What you decide on the page. Together with the transcript and the vertical frame,
    it gives the plan."""

    model_config = ConfigDict(extra="forbid")

    # The ID of a caption style. None: no captions.
    captions: str | None = "bold"
    headline: str = Field(default="", max_length=120)
    headline_seconds: float = Field(default=3.0, ge=0, le=600)
    shorten_silences: bool = True
    longest_gap_ms: int = Field(default=700, ge=300, le=5_000)
    kept_gap_ms: int = Field(default=250, ge=160, le=1_000)
    remove_fillers: bool = True
    # Keys of cuts that you switched: suggested ones on, automatic ones off.
    switched: list[str] = Field(default_factory=list, max_length=500)
    zooms: bool = False
    even_loudness: bool = True
