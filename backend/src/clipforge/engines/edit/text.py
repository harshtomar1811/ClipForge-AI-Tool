"""Prepares words for the picture."""

import re
import unicodedata

from clipforge.engines.edit.fonts import Font
from clipforge.engines.edit.styles import CaptionStyle

_SENTENCE_END = re.compile(r"[.!?…।॥][\"')\]”’]*$")  # noqa: RUF001
# What may go in short captions. Question and exclamation marks stay.
_QUIET_SIGNS = re.compile(r"^[\"'(\[“„‘]+|[,;:.।॥…\"')\]”’–—-]+$")  # noqa: RUF001


def ends_sentence(word: str) -> bool:
    return bool(_SENTENCE_END.search(word))


def drawable(text: str, font: Font) -> str:
    """Leave out emoji and control characters. The fonts cannot draw them."""
    kept = []
    for letter in unicodedata.normalize("NFC", text):
        kind = unicodedata.category(letter)
        if letter.isspace():
            kept.append(" ")
        elif letter in "\u200c\u200d" or font.knows(letter) or kind[0] in "LMN":
            # Other letters come from a font of the computer. Joiners shape Hindi words.
            kept.append(letter)
    return " ".join("".join(kept).split())


def for_captions(word: str, style: CaptionStyle, font: Font) -> str:
    text = drawable(word, font)
    if not style.punctuation:
        # "3.5" keeps its point, because it is not at the end.
        text = _QUIET_SIGNS.sub("", text) or ""
    return text.upper() if style.uppercase else text
