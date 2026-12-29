"""Puts an edit plan together from the transcript, the vertical frame and your choices."""

from collections.abc import Sequence

from clipforge.engines.edit.cuts import find_cuts
from clipforge.engines.edit.levels import SoundLevels
from clipforge.engines.edit.styles import CaptionStyle
from clipforge.engines.edit.types import (
    EditChoices,
    EditPlan,
    Headline,
    PlanWord,
    Zoom,
)
from clipforge.engines.highlights.words import COMMON
from clipforge.engines.speech.text import normalise
from clipforge.engines.speech.types import Mark, Segment, Span, TranscriptWord
from clipforge.engines.vision.types import Layout, Part, Reason

# Common for online videos. The apps turn louder ones down anyway.
LOUDNESS = -14.0

# If more words than this would stand out, none of them would.
_MOST_STRONG = 0.3

_ZOOM_FACTOR = 1.08
_ZOOM_MS = 2_000
_ZOOM_STAYS_MS = 1_500
_ZOOM_BEFORE_MS = 300
_BETWEEN_ZOOMS_MS = 6_000


def make_plan(
    clip: Span,
    *,
    size: tuple[int, int],
    segments: Sequence[Segment],
    marks: Sequence[Mark],
    parts: Sequence[Part],
    headlines: Sequence[str],
    style: CaptionStyle | None,
    choices: EditChoices,
    levels: SoundLevels | None = None,
) -> EditPlan:
    """The same inputs always give the same plan."""
    # A word belongs to the clip if its middle does.
    said = [
        (word, segment.speaker)
        for segment in segments
        for word in segment.words
        if clip.start_ms <= (word.start_ms + word.end_ms) / 2 < clip.end_ms
    ]
    strong = find_strong_words([word.text for word, _ in said], headlines)
    words = [
        PlanWord(
            start_ms=max(clip.start_ms, word.start_ms),
            end_ms=min(clip.end_ms, word.end_ms),
            text=word.text,
            speaker=speaker,
            is_strong=index in strong,
        )
        for index, (word, speaker) in enumerate(said)
    ]
    spoken: list[TranscriptWord] = [word for word, _ in said]
    headline = " ".join(choices.headline.split())
    parts = fit_parts(parts, clip)
    return EditPlan(
        start_ms=clip.start_ms,
        end_ms=clip.end_ms,
        width=size[0],
        height=size[1],
        parts=parts,
        cuts=find_cuts(clip, spoken, marks, choices, levels),
        words=words,
        captions=style,
        headline=Headline(text=headline, seconds=choices.headline_seconds) if headline else None,
        zooms=find_zooms(parts, words) if choices.zooms else [],
        loudness=LOUDNESS if choices.even_loudness else None,
    )


def fit_parts(parts: Sequence[Part], clip: Span) -> list[Part]:
    """The layouts from the beginning to the end of the clip.

    You can make a clip longer than what was framed. Nobody has looked for faces there
    yet, so the whole picture is shown, and nothing is cut off.
    """
    fitted: list[Part] = []
    time = clip.start_ms

    def show_everything(until: int) -> None:
        if until > time:
            fitted.append(
                Part(start_ms=time, end_ms=until, layout=Layout.FIT, reason=Reason.UNCLEAR)
            )

    for part in sorted(parts, key=lambda part: part.start_ms):
        start, end = max(time, part.start_ms), min(clip.end_ms, part.end_ms)
        if end <= start:
            continue
        show_everything(start)
        fitted.append(part.model_copy(update={"start_ms": start, "end_ms": end}))
        time = end
    show_everything(clip.end_ms)
    return fitted


def find_strong_words(words: Sequence[str], headlines: Sequence[str]) -> set[int]:
    """The places of the most important words.

    The language model has already said what a clip is about: in its headlines. So the
    words of the headlines are the important ones, and numbers are as well.
    """
    numbers = {i for i, word in enumerate(words) if any(letter.isdigit() for letter in word)}
    important = {normalise(word) for headline in headlines for word in headline.split()} - COMMON
    named = {
        i for i, word in enumerate(words) if len(key := normalise(word)) > 2 and key in important
    }
    most = _MOST_STRONG * len(words)
    if len(numbers | named) <= most:
        return numbers | named
    return numbers if len(numbers) <= most else set()


def find_zooms(parts: Sequence[Part], words: Sequence[PlanWord]) -> list[Zoom]:
    """Come a little closer at an important word, and not more often than every 6 seconds.

    Only when one person fills the picture. A slide or a split screen should stand still.
    """
    zooms: list[Zoom] = []
    for word in words:
        if not word.is_strong:
            continue
        part = next((p for p in parts if p.start_ms <= word.start_ms < p.end_ms), None)
        if part is None or part.layout not in (Layout.SINGLE, Layout.CENTRE):
            continue
        start = max(part.start_ms, word.start_ms - _ZOOM_BEFORE_MS)
        if zooms and start - zooms[-1].until_ms < _BETWEEN_ZOOMS_MS:
            continue
        if part.end_ms - start < _ZOOM_MS:
            continue  # It would jump away in the middle of the movement.
        end = start + _ZOOM_MS
        zooms.append(
            Zoom(
                start_ms=start,
                end_ms=end,
                until_ms=min(part.end_ms, end + _ZOOM_STAYS_MS),
                factor=_ZOOM_FACTOR,
            )
        )
    return zooms
