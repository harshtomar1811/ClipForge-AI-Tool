"""The plain data of framing. Shared by the engine, the database and the web page.

Places and sizes are parts of the picture, from 0 to 1. So they fit the small preview,
the full video and every export. Times are milliseconds from the start of the video.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from clipforge.engines.speech.types import RunReport, Span


class Layout(StrEnum):
    # One vertical window that follows a person, or a small group.
    SINGLE = "single"
    # Two windows, one above the other.
    SPLIT = "split"
    # The whole picture, over a blurred copy of itself.
    FIT = "fit"
    # One window in the middle that does not move.
    CENTRE = "centre"


class Reason(StrEnum):
    """Why a part got its layout. The page shows a sentence for each."""

    ONE_PERSON = "one_person"
    SPEAKER = "speaker"
    GROUP = "group"
    BOTH_TALK = "both_talk"
    NO_FACE = "no_face"
    SCREEN = "screen"
    UNCLEAR = "unclear"
    SMALL_FACES = "small_faces"
    MANUAL = "manual"


# Faces are followed at 25 pictures a second, so there is one every 40 milliseconds.
PICTURE_MS = 40

# A person should look at these.
UNCERTAIN = frozenset({Reason.UNCLEAR, Reason.SMALL_FACES})


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True)


class Point(_Data):
    """Where the upper left corner of a window is at one moment."""

    time_ms: int
    x: float
    y: float


class Window(_Data):
    """A window that moves over the picture. Its size stays the same.

    Between two points it moves in a straight line. Before the first and after the last
    one it stands still.
    """

    width: float
    height: float
    points: list[Point] = Field(min_length=1)

    def at(self, time_ms: float) -> tuple[float, float]:
        before = self.points[0]
        for after in self.points:
            if after.time_ms >= time_ms:
                break
            before = after
        else:
            return self.points[-1].x, self.points[-1].y
        length = after.time_ms - before.time_ms
        part = (time_ms - before.time_ms) / length if length > 0 else 1.0
        part = max(0.0, part)
        return (
            before.x + part * (after.x - before.x),
            before.y + part * (after.y - before.y),
        )


class Part(Span):
    """A piece of a clip with one layout. It never crosses a camera cut."""

    layout: Layout
    reason: Reason
    people: list[int] = Field(default_factory=list)
    windows: list[Window] = Field(default_factory=list)
    # How far the chosen person was ahead of the others, from 0 to 1.
    confidence: float = 1.0

    @property
    def is_uncertain(self) -> bool:
        return self.reason in UNCERTAIN


class Voice(Span):
    """Words of one voice from the transcript, without a longer pause."""

    # None: the transcript does not know who spoke.
    speaker: int | None = None


class Shot(Span):
    is_screen: bool = False


class TrackData(_Data):
    """One face in one shot. A row for each picture, 25 times a second."""

    shot: int
    person: int
    first: int
    # x, y, width, height, height of the eyes.
    boxes: list[tuple[float, float, float, float, float]]
    talking: list[float]


class FramingFile(Span):
    """Everything that framing found out about one clip."""

    # The size of the video, for the shape of the windows.
    width: int
    height: int
    shots: list[Shot]
    tracks: list[TrackData]
    people: int
    # For each person, the voice of the transcript that belongs to it, if it is known.
    voice_of: dict[int, int]
    parts: list[Part]
    run: RunReport
