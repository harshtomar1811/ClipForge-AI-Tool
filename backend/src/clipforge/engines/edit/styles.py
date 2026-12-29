"""How captions look. Three styles are built in, and you can add your own."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Colour = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]

# Good colours for text on a video. You can choose any other one as well.
COLOURS = {
    "White": "#FFFFFF",
    "Yellow": "#FFE14D",
    "Orange": "#FF9F1C",
    "Red": "#FF4D5E",
    "Pink": "#FF7AC6",
    "Violet": "#B9A8FF",
    "Purple": "#5831F9",
    "Blue": "#3B82F6",
    "Light blue": "#7DE8FF",
    "Green": "#4ADE80",
    "Dark blue": "#0B0E1A",
    "Black": "#000000",
}

SMALLEST_SIZE, LARGEST_SIZE = 0.02, 0.09
HIGHEST_POSITION, LOWEST_POSITION = 0.15, 0.95
WIDEST_OUTLINE = 0.01
MOST_WORDS = 7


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
    size: float = Field(default=0.044, ge=SMALLEST_SIZE, le=LARGEST_SIZE)
    uppercase: bool = False
    colour: Colour = "#FFFFFF"
    highlight: Highlight = Highlight.COLOUR
    highlight_colour: Colour = "#FFE14D"
    # For important words. None: like all the others.
    strong_colour: Colour | None = None
    outline_colour: Colour = "#000000"
    outline: float = Field(default=0.0035, ge=0, le=WIDEST_OUTLINE)
    shadow: float = Field(default=0.0, ge=0, le=0.01)
    # A dark plate behind all words. 0: none, 1: solid.
    plate: float = Field(default=0.0, ge=0, le=1)
    plate_colour: Colour = "#000000"
    most_words: int = Field(default=4, ge=1, le=MOST_WORDS)
    # Where the lower edge of the captions is, from the top. The apps draw their own
    # buttons and texts over the lowest quarter.
    position: float = Field(default=0.72, ge=HIGHEST_POSITION, le=LOWEST_POSITION)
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
