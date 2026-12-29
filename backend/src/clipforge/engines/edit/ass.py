"""Writes captions and headline as an ASS file, which FFmpeg draws into the picture.

ASS is an old format for subtitles, and it can do much more than others: fonts, colours,
outlines and movement. Everything between { and } is a command, for example {\\\\b1} for
bold. So braces and backslashes in a transcript must never get through.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from clipforge.engines.edit.captions import (
    SIDE_MARGIN,
    USABLE_WIDTH,
    CaptionLine,
    ShownWord,
    make_captions,
)
from clipforge.engines.edit.fonts import Font, load_font
from clipforge.engines.edit.styles import CaptionStyle, FontName, Highlight
from clipforge.engines.edit.text import drawable
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import EditPlan

# The file has its own coordinates. The drawer enlarges them for a 4K export.
WIDTH, HEIGHT = 1080, 1920

HEADLINE_SIZE = 0.035
HEADLINE_TOP = 0.115
# The space between the letters and the edge of the plate.
HEADLINE_SPACE = 0.42 * HEADLINE_SIZE
HEADLINE_COLOUR, HEADLINE_PLATE = "#10131F", "#FFFFFF"
_HEADLINE_ROWS = 3
# Rather a little smaller than one more row, which would cover the forehead.
_SMALLEST = 0.85

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
"""
_EVENTS = """
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def write_ass(plan: EditPlan, time: TimeMap) -> str:
    """The complete file, or an empty text if there is nothing to draw."""
    styles, events = [], []
    if plan.captions is not None and (lines := make_captions(plan, time)):
        font = load_font(plan.captions.font)
        styles += _caption_styles(plan.captions, font)
        for line in lines:
            events += _draw_line(line, plan.captions)
    if (headline := place_headline(plan, time)) is not None:
        styles.append(_headline_style(load_font(headline.font)))
        events.append(_draw_headline(headline))
    if not events:
        return ""
    header = _HEADER.format(width=WIDTH, height=HEIGHT)
    return header + "\n".join(styles) + "\n" + _EVENTS + "\n".join(events) + "\n"


def escape(text: str) -> str:
    """Text that can only be text."""
    text = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]", " ", text)
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


def _colour(colour: str, alpha: float = 0.0) -> str:
    """#RRGGBB becomes &HAABBGGRR. Here, 00 is solid and FF is invisible."""
    red, green, blue = colour[1:3], colour[3:5], colour[5:7]
    return f"&H{round(alpha * 255):02X}{blue}{green}{red}".upper()


def _inline(colour: str) -> str:
    return "&H" + _colour(colour)[4:] + "&"


def _clock(ms: float) -> str:
    """Hundredths, rounded down, so that nothing appears one picture late."""
    hundredths = max(0, int(ms / 10))
    minutes, rest = divmod(hundredths, 6_000)
    return f"{minutes // 60}:{minutes % 60:02}:{rest // 100:02}.{rest % 100:02}"


def _event(layer: int, start: float, end: float, style: str, text: str, below: int = 0) -> str:
    return f"Dialogue: {layer},{_clock(start)},{_clock(end)},{style},,0,0,{below},,{text}"


def _style(name: str, font: Font, size: float, more: str) -> str:
    # The size of the letters becomes the line height that ASS wants.
    return f"Style: {name},{font.family},{size * HEIGHT * font.line_height:.1f},{more}"


# Captions


def _caption_styles(style: CaptionStyle, font: Font) -> list[str]:
    side = round(SIDE_MARGIN * WIDTH)
    below = round((1 - style.position) * HEIGHT)
    outline, shadow = style.outline * HEIGHT, style.shadow * HEIGHT
    border, plate = 1, _colour(style.outline_colour, 0.35)
    if style.plate:
        # One plate behind all rows. Its "shadow" is the space around the text.
        border, shadow = 4, 0.35 * style.size * HEIGHT
        plate = _colour(style.plate_colour, 1 - style.plate)
    colours = ",".join(
        [
            _colour(style.colour),
            _colour(style.colour),
            _colour(style.outline_colour),
            plate,
        ]
    )
    rest = f"0,0,0,0,100,100,0,0,{border},{outline:.1f},{shadow:.1f}"
    return [
        _style("Caption", font, style.size, f"{colours},{rest},2,{side},{side},{below},1"),
        _style("Middle", font, style.size, f"{colours},{rest},5,{side},{side},0,1"),
        # A clean plate behind single words. Here, the "outline" is the space around them.
        *(
            _style(
                f"{name}Box",
                font,
                style.size,
                f"{colours},0,0,0,0,100,100,0,0,3,0,0,{place},{side},{side},{margin},1",
            )
            for name, place, margin in (("Caption", 2, below), ("Middle", 5, 0))
        ),
    ]


def _draw_line(line: CaptionLine, style: CaptionStyle) -> list[str]:
    """The same line several times, each time with another word standing out."""
    name = "Middle" if line.position is None else "Caption"
    below = 0 if line.position is None else round((1 - line.position) * HEIGHT)
    words = line.words
    if style.highlight == Highlight.NONE:
        text = _start(line, style, is_first=True) + _text(line, style, None)
        return [_event(1, line.start_ms, line.end_ms, name, text, below)]
    events = []
    for index, word in enumerate(words):
        begin = line.start_ms if index == 0 else word.start_ms
        end = words[index + 1].start_ms if index + 1 < len(words) else line.end_ms
        if _clock(begin) == _clock(end):
            continue
        start = _start(line, style, is_first=index == 0)
        if style.highlight == Highlight.BOX:
            # Below the words, the same line again with nothing but the plate of one word.
            box = start + _box(line, style, word)
            events.append(_event(0, begin, end, f"{name}Box", box, below))
        events.append(_event(1, begin, end, name, start + _text(line, style, word), below))
    return events


def _start(line: CaptionLine, style: CaptionStyle, *, is_first: bool) -> str:
    size = line.scale * 100
    commands = f"\\fscx{size:.0f}\\fscy{size:.0f}" if line.scale < 1 else ""
    if style.animated and is_first:
        small = size * 0.86
        commands = f"\\fscx{small:.0f}\\fscy{small:.0f}\\t(0,90,\\fscx{size:.0f}\\fscy{size:.0f})"
    return f"{{{commands}}}" if commands else ""


def _text(line: CaptionLine, style: CaptionStyle, current: ShownWord | None) -> str:
    def draw(word: ShownWord) -> str:
        colour = None
        if word is current and style.highlight == Highlight.COLOUR:
            colour = style.highlight_colour
        elif word.is_strong:
            colour = style.strong_colour
        if colour is None:
            return escape(word.text)
        return f"{{\\1c{_inline(colour)}}}{escape(word.text)}{{\\1c{_inline(style.colour)}}}"

    return "\\N".join(" ".join(draw(word) for word in row) for row in line.rows)


def _box(line: CaptionLine, style: CaptionStyle, current: ShownWord) -> str:
    colour = _inline(style.highlight_colour)
    across, down = 0.2 * style.size * HEIGHT, 0.02 * style.size * HEIGHT
    hidden = "{\\alpha&HFF&\\bord0}"
    shown = f"{{\\alpha&H00&\\xbord{across:.1f}\\ybord{down:.1f}\\1c{colour}\\3c{colour}}}"

    def draw(word: ShownWord) -> str:
        text = escape(word.text)
        return f"{shown}{text}{hidden}" if word is current else text

    return hidden + "\\N".join(" ".join(draw(word) for word in row) for row in line.rows)


# Headline


def _headline_style(font: Font) -> str:
    side = round(SIDE_MARGIN * WIDTH)
    text, plate = _colour(HEADLINE_COLOUR), _colour(HEADLINE_PLATE)
    colours = ",".join([text, text, plate, plate])
    rest = f"0,0,0,0,100,100,0,0,4,0,{HEADLINE_SPACE * HEIGHT:.1f}"
    top = round(HEADLINE_TOP * HEIGHT)
    return _style("Headline", font, HEADLINE_SIZE, f"{colours},{rest},8,{side},{side},{top},1")


@dataclass(frozen=True, slots=True)
class PlacedHeadline:
    """A headline in rows that fit. `scale` is below 1 if the text had to become smaller."""

    rows: tuple[str, ...]
    scale: float
    end_ms: float
    font: FontName


def place_headline(plan: EditPlan, time: TimeMap) -> PlacedHeadline | None:
    if plan.headline is None:
        return None
    name = plan.captions.font if plan.captions else CaptionStyle().font
    font = load_font(name)
    text = drawable(plan.headline.text, font)
    if not text:
        return None
    rows, scale = arrange_headline(text.split(), font)
    end = min(time.length_ms, plan.headline.seconds * 1000 or time.length_ms)
    return PlacedHeadline(tuple(rows), scale, end, name)


def _draw_headline(headline: PlacedHeadline) -> str:
    size = round(headline.scale * 100)
    smaller = f"\\fscx{size}\\fscy{size}" if headline.scale < 1 else ""
    text = "\\N".join(escape(row) for row in headline.rows)
    return _event(2, 0, headline.end_ms, "Headline", f"{{\\fad(0,200){smaller}}}{text}")


def arrange_headline(words: Sequence[str], font: Font) -> tuple[list[str], float]:
    """As few rows as possible, with nearly the same width. Smaller text if it must be."""
    room = USABLE_WIDTH * WIDTH / HEIGHT / HEADLINE_SIZE
    widest = max(font.width(word) for word in words)
    total = font.width(" ".join(words))
    for count in range(1, _HEADLINE_ROWS + 1):
        width = max(widest, total / count)
        while len(rows := _balance(words, font, width)) > count:
            width *= 1.03
        needed = max(font.width(row) for row in rows)
        if room / needed >= _SMALLEST:
            return rows, min(1.0, room / needed)
    return rows, room / needed


def _balance(words: Sequence[str], font: Font, width: float) -> list[str]:
    rows = [words[0]]
    for word in words[1:]:
        longer = f"{rows[-1]} {word}"
        if font.width(longer) <= width:
            rows[-1] = longer
        else:
            rows.append(word)
    return rows
