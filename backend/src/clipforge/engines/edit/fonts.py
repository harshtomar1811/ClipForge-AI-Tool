"""The fonts of the captions, and how wide a text gets."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont

from clipforge.engines.edit.styles import FontName

FOLDER = Path(__file__).parent / "fonts"

_FILES = {
    FontName.POPPINS: "Poppins-ExtraBold.ttf",
    FontName.BALOO: "Baloo2-ExtraBold.ttf",
    FontName.MUKTA: "Mukta-SemiBold.ttf",
}
LABELS = {FontName.POPPINS: "Poppins", FontName.BALOO: "Baloo", FontName.MUKTA: "Mukta"}


@dataclass(frozen=True)
class Font:
    path: Path
    # The name under which the caption drawer finds it.
    family: str
    # How far a line reaches above and below the line that the letters stand on.
    ascent: float
    descent: float
    widths: dict[int, float]

    @property
    def line_height(self) -> float:
        """The drawer measures a font by this, and not by the size of its letters."""
        return self.ascent + self.descent

    def width(self, text: str) -> float:
        """For a letter size of 1. Hindi letters that join get a little narrower than this."""
        return sum(self.widths.get(ord(letter), 0.6) for letter in text)

    def knows(self, letter: str) -> bool:
        return ord(letter) in self.widths


@lru_cache
def load_font(name: FontName) -> Font:
    path = FOLDER / _FILES[name]
    with TTFont(path, lazy=True) as file:
        unit = file["head"].unitsPerEm
        advance = file["hmtx"].metrics
        measures = file["OS/2"]
        return Font(
            path=path,
            family=file["name"].getDebugName(1),
            ascent=measures.usWinAscent / unit,
            descent=measures.usWinDescent / unit,
            widths={code: advance[glyph][0] / unit for code, glyph in file.getBestCmap().items()},
        )
