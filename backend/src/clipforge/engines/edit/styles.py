"""How captions look. Three styles are built in, and you can add your own."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Colour = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class FontName(StrEnum):
    """The fonts that come with ClipForge. All of them have Latin and Devanagari letters."""

    POPPINS = "poppins"
    BALOO = "baloo"
    MUKTA = "mukta"


class Highlight(StrEnum):
    """How the word that is being spoken stands out."""

    NONE = "none"
    # The word itself changes its colour.
    COLOUR = "colour"
    # A coloured shape appears behind the word.
    BOX = "box"


class CaptionStyle(BaseModel):
    """Sizes are parts of the height of the picture, so that they fit every export."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    font: FontName = FontName.POPPINS
    size: float = Field(default=0.044, ge=0.02, le=0.09)
    uppercase: bool = False
    colour: Colour = "#FFFFFF"
    highlight: Highlight = Highlight.COLOUR
    highlight_colour: Colour = "#FFE14D"
    # For important words. None: like all the others.
    strong_colour: Colour | None = None
    outline_colour: Colour = "#000000"
    outline: float = Field(default=0.0035, ge=0, le=0.01)
    shadow: float = Field(default=0.0, ge=0, le=0.01)
    # A dark plate behind all words. 0: none, 1: solid.
    plate: float = Field(default=0.0, ge=0, le=1)
    plate_colour: Colour = "#000000"
    most_words: int = Field(default=4, ge=1, le=7)
    # Where the lower edge of the captions is, from the top. The apps draw their own
    # buttons and texts over the lowest quarter.
    position: float = Field(default=0.72, ge=0.15, le=0.95)
    # Commas and full stops are often left out of short captions.
    punctuation: bool = False
    # Each new line appears with a short soft movement.
    animated: bool = True


BUILT_IN: dict[str, tuple[str, CaptionStyle]] = {
    "bold": (
        "Bold",
        CaptionStyle(
            font=FontName.POPPINS,
            size=0.046,
            uppercase=True,
            highlight_colour="#FFE14D",
            strong_colour="#7DE8FF",
            outline=0.0042,
            shadow=0.0016,
            most_words=3,
        ),
    ),
    "calm": (
        "Calm",
        CaptionStyle(
            font=FontName.MUKTA,
            size=0.036,
            highlight_colour="#B9A8FF",
            outline=0.0,
            plate=0.72,
            plate_colour="#0B0E1A",
            most_words=5,
            punctuation=True,
            animated=False,
        ),
    ),
    "spotlight": (
        "Spotlight",
        CaptionStyle(
            font=FontName.BALOO,
            size=0.05,
            highlight=Highlight.BOX,
            highlight_colour="#5831F9",
            outline=0.0035,
            most_words=4,
        ),
    ),
}
