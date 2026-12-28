"""Groups words into short lines that are easy to read while watching."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from clipforge.engines.edit.fonts import Font, load_font
from clipforge.engines.edit.styles import CaptionStyle
from clipforge.engines.edit.text import ends_sentence, for_captions
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import EditPlan, PlanWord
from clipforge.engines.vision.types import Layout

# A pause of this length starts a new line.
_BREAK_MS = 350
_LONGEST_MS = 3_500
# After the last word, the line stays a little, but never into the next one.
_STAY_MS = 450
# In the layout with the whole picture, captions may go down to here to stay beside it.
_LOWEST = 0.84
_SPACE = 0.015

# The width of all apps' buttons on the right, on both sides, so that text stays centred.
SIDE_MARGIN = 0.11
USABLE_WIDTH = 1 - 2 * SIDE_MARGIN


@dataclass(frozen=True, slots=True)
class ShownWord:
    text: str
    # When it is spoken, in milliseconds of the finished clip.
    start_ms: float
    end_ms: float
    is_strong: bool


@dataclass(frozen=True, slots=True)
class CaptionLine:
    """A few words that are visible together, in one or two rows."""

    rows: tuple[tuple[ShownWord, ...], ...]
    start_ms: float
    end_ms: float
    # Smaller than usual, if a word would not fit.
    scale: float
    # Where its lower edge is, as a part of the height. None: in the middle, between the
    # two pictures of a split screen. Anywhere else it would cover a face.
    position: float | None

    @property
    def words(self) -> list[ShownWord]:
        return [word for row in self.rows for word in row]


def make_captions(plan: EditPlan, time: TimeMap) -> list[CaptionLine]:
    if plan.captions is None:
        return []
    style, font = plan.captions, load_font(plan.captions.font)
    lines: list[CaptionLine] = []
    for phrase, layout in _phrases(plan, time):
        for group in _divide(phrase, style, font):
            rows, scale = _arrange([word for word, _ in group], style, font)
            start, end = group[0][0].start_ms, group[-1][0].end_ms
            position = _place(plan, layout, len(rows), style.size * scale * font.line_height)
            lines.append(CaptionLine(rows, start, end, scale, position))
    return _close_gaps(lines, time.length_ms)


def _place(plan: EditPlan, layout: Layout, rows: int, height: float) -> float | None:
    assert plan.captions is not None  # noqa: S101
    if layout == Layout.SPLIT:
        return None
    # A second row grows to both sides. Upwards alone, it would cover the mouth.
    usual = min(0.97, plan.captions.position + (rows - 1) * height / 2)
    if layout == Layout.FIT:
        # Below the whole picture, if there is enough space. A slide stays readable.
        below = 0.5 + min(1.0, 9 / 16 * plan.height / plan.width) / 2
        return max(usual, min(_LOWEST, below + _SPACE + rows * height))
    return usual


_Shown = tuple[ShownWord, PlanWord]


def _phrases(plan: EditPlan, time: TimeMap) -> list[tuple[list[_Shown], Layout]]:
    """Words up to the next pause, the end of a sentence, another speaker or layout."""
    assert plan.captions is not None  # noqa: S101
    phrases: list[tuple[list[_Shown], Layout]] = []
    for word in plan.words:
        start, end = time.near(word.start_ms), time.near(word.end_ms)
        text = for_captions(word.text, plan.captions, load_font(plan.captions.font))
        # Its middle decides. A very short word is still a word.
        if not text or time.to_output((word.start_ms + word.end_ms) / 2) is None:
            continue
        layout = plan.part_at(word.start_ms).layout
        shown = ShownWord(text, start, end, word.is_strong)
        if phrases:
            phrase, previous = phrases[-1]
            before, plan_word = phrase[-1]
            if (
                start - before.end_ms < _BREAK_MS
                and plan_word.speaker == word.speaker
                and previous == layout
                and not ends_sentence(plan_word.text)
            ):
                phrase.append((shown, word))
                continue
        phrases.append(([(shown, word)], layout))
    return phrases


def _divide(phrase: list[_Shown], style: CaptionStyle, font: Font) -> list[list[_Shown]]:
    """Cut a phrase into lines of similar length. No word should be left alone.

    `best[n]` is the lowest price for the first n words, and `cut[n]` where its last line
    begins. Every line gets a price: high if it is much shorter or longer than usual.
    """
    count = len(phrase)
    wanted = min(style.most_words, max(2.0, style.most_words * 0.85))
    best = [0.0] + [float("inf")] * count
    cut = [0] * (count + 1)
    for end in range(1, count + 1):
        for begin in range(max(0, end - style.most_words), end):
            words = [word for word, _ in phrase[begin:end]]
            size = end - begin
            price = (size - wanted) ** 2 + (4.0 if size == 1 and count > 1 else 0.0)
            if size > 1:
                rows, scale = _arrange(words, style, font)
                price += (12.0 if scale < 1 else 0.0) + 1.5 * (len(rows) - 1)
                price += 6.0 if words[-1].end_ms - words[0].start_ms > _LONGEST_MS else 0.0
            if best[begin] + price < best[end]:
                best[end], cut[end] = best[begin] + price, begin
    groups = []
    end = count
    while end:
        groups.append(phrase[cut[end] : end])
        end = cut[end]
    return groups[::-1]


def _arrange(
    words: Sequence[ShownWord], style: CaptionStyle, font: Font
) -> tuple[tuple[tuple[ShownWord, ...], ...], float]:
    """One or two rows, and how much smaller the text must be to fit."""
    # The picture is 9 wide and 16 high, and sizes are parts of its height.
    room = USABLE_WIDTH * 9 / 16 / style.size
    space = font.width(" ")

    def width(row: Sequence[ShownWord]) -> float:
        return sum(font.width(word.text) for word in row) + space * (len(row) - 1)

    if width(words) <= room or len(words) == 1:
        return (tuple(words),), min(1.0, room / max(width(words), 0.01))
    # The two rows should have nearly the same width.
    splits = [(tuple(words[:i]), tuple(words[i:])) for i in range(1, len(words))]
    rows = min(splits, key=lambda split: max(width(split[0]), width(split[1])))
    return rows, min(1.0, room / max(width(row) for row in rows))


def _close_gaps(lines: list[CaptionLine], length_ms: float) -> list[CaptionLine]:
    """Without this, the text would blink between two lines."""
    if not lines:
        return []
    ends = [following.start_ms for _, following in pairwise(lines)] + [length_ms]
    return [
        CaptionLine(
            line.rows,
            line.start_ms,
            max(line.start_ms + 1, min(line.end_ms + _STAY_MS, limit)),
            line.scale,
            line.position,
        )
        for line, limit in zip(lines, ends, strict=True)
    ]
