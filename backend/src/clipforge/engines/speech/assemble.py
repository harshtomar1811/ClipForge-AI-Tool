"""Builds the transcript from words, speakers and pieces of speech."""

import re
from collections.abc import Sequence

from clipforge.engines.speech.text import normalise
from clipforge.engines.speech.types import (
    Filler,
    Language,
    Mark,
    MarkKind,
    Segment,
    Span,
    TranscriptWord,
    Turn,
    Word,
)

# A word this close to a turn still belongs to it.
NEAR_MS = 1_000

# When a sentence ends. The last two are the Hindi full stop.
_END = re.compile(r"[.!?…।॥][\"')\]”’]*$")  # noqa: RUF001
LONG_BREAK_MS = 1_000
LONGEST_SEGMENT_MS = 15_000
# A sentence this long is split at its next comma or short break.
COMFORTABLE_SEGMENT_MS = 10_000
SHORT_BREAK_MS = 250

SILENCE_MS = 700
UNCLEAR_MS = 250

SOUND_FILLERS = frozenset(
    [
        "um",
        "umm",
        "ummm",
        "uh",
        "uhh",
        "uhm",
        "uhmm",
        "erm",
        "er",
        "hm",
        "hmm",
        "hmmm",
        "mm",
        "mmm",
        "mhm",
        "अं",
        "उम्म",
        "हम्म",
        "ह्म्म",
        "अम्म",
    ]
)

_ENGLISH_FILLERS = "basically|actually|literally|honestly|you know|i mean|sort of|kind of"
WORD_FILLERS = {
    Language.ENGLISH: _ENGLISH_FILLERS,
    Language.HINGLISH: f"{_ENGLISH_FILLERS}|matlab|yaani|yani|aap samajh rahe",
    Language.HINDI: f"{_ENGLISH_FILLERS}|मतलब|यानी|यानि|बेसिकली|एक्चुअली",
}


def ends_sentence(word: str) -> bool:
    """Does this word end with a full stop, a question mark or something similar?"""
    return bool(_END.search(word))


def assign_speakers(words: Sequence[Word], turns: Sequence[Turn]) -> list[int | None]:
    """Give each word the speaker whose turn covers most of it."""
    speakers: list[int | None] = []
    first = 0
    for word in words:
        while first < len(turns) and turns[first].end_ms < word.start_ms - NEAR_MS:
            first += 1
        best: Turn | None = None
        best_score = -float("inf")
        for turn in turns[first:]:
            if turn.start_ms > word.end_ms + NEAR_MS:
                break
            overlap = turn.overlap_ms(word.start_ms, word.end_ms)
            distance = max(turn.start_ms - word.end_ms, word.start_ms - turn.end_ms, 0)
            score = overlap if overlap else -distance
            if score > best_score:
                best, best_score = turn, score
        speakers.append(best.speaker if best else None)
    return _smooth(words, speakers)


def _smooth(words: Sequence[Word], speakers: list[int | None]) -> list[int | None]:
    """Repair single words that jump to another speaker inside a sentence."""
    smooth = list(speakers)
    for index in range(1, len(words) - 1):
        before, here, after = smooth[index - 1], smooth[index], speakers[index + 1]
        gap = max(
            words[index].start_ms - words[index - 1].end_ms,
            words[index + 1].start_ms - words[index].end_ms,
        )
        # A real answer such as "Yes." stands alone, with a break or a full stop.
        inside = gap < SHORT_BREAK_MS and not _END.search(words[index - 1].text)
        if before == after != here and inside:
            smooth[index] = before
    return smooth


def build_segments(
    words: Sequence[Word], speakers: Sequence[int | None], language: Language
) -> list[Segment]:
    """Group words into sentences. A new speaker always begins a new segment."""
    fillers = find_fillers(words, language)
    segments = []
    begin = 0
    for index in range(len(words)):
        is_last = index == len(words) - 1
        if is_last or _ends_here(words, speakers, begin, index):
            group = range(begin, index + 1)
            segments.append(
                Segment(
                    start_ms=words[begin].start_ms,
                    end_ms=words[index].end_ms,
                    speaker=speakers[begin],
                    text=" ".join(words[i].text for i in group),
                    confidence=round(sum(words[i].confidence for i in group) / len(group), 3),
                    words=[
                        TranscriptWord(**words[i].model_dump(), filler=fillers[i]) for i in group
                    ],
                )
            )
            begin = index + 1
    return segments


def _ends_here(
    words: Sequence[Word], speakers: Sequence[int | None], begin: int, index: int
) -> bool:
    word, following = words[index], words[index + 1]
    gap = following.start_ms - word.end_ms
    length = word.end_ms - words[begin].start_ms
    if speakers[index] != speakers[index + 1] or gap >= LONG_BREAK_MS:
        return True
    if _END.search(word.text):
        # "3.5" and "Dr." look like the end of a sentence. A capital or a break after
        # it makes that likely. Hindi has no capitals, but its full stop is certain.
        return gap >= 100 or not following.text[:1].islower()
    if length >= COMFORTABLE_SEGMENT_MS and (word.text.endswith(",") or gap >= SHORT_BREAK_MS):
        return True
    return following.end_ms - words[begin].start_ms > LONGEST_SEGMENT_MS


def find_fillers(words: Sequence[Word], language: Language) -> list[Filler | None]:
    keys = [normalise(word.text) for word in words]
    found: list[Filler | None] = [Filler.SOUND if key in SOUND_FILLERS else None for key in keys]
    phrases = [
        [normalise(part) for part in phrase.split()] for phrase in WORD_FILLERS[language].split("|")
    ]
    for index in range(len(keys)):
        for phrase in phrases:
            if keys[index : index + len(phrase)] == phrase:
                found[index : index + len(phrase)] = [Filler.WORD] * len(phrase)
    return found


def find_marks(words: Sequence[Word], speech: Sequence[Span], total_ms: int) -> list[Mark]:
    """Silences that could be shortened, and speech that has no words."""
    marks = []
    edges = [0, *(edge for word in words for edge in (word.start_ms, word.end_ms)), total_ms]
    # Between the end of one word and the start of the next.
    for start, end in zip(edges[::2], edges[1::2], strict=True):
        if end - start < UNCLEAR_MS:
            continue
        inside = [
            Span(start_ms=max(piece.start_ms, start), end_ms=min(piece.end_ms, end))
            for piece in speech
            if piece.overlap_ms(start, end) >= UNCLEAR_MS
        ]
        quiet_from = start
        for piece in [*inside, Span(start_ms=end, end_ms=end)]:
            if piece.start_ms - quiet_from >= SILENCE_MS:
                marks.append(
                    Mark(kind=MarkKind.SILENCE, start_ms=quiet_from, end_ms=piece.start_ms)
                )
            quiet_from = piece.end_ms
        marks += [
            Mark(kind=MarkKind.UNCLEAR, start_ms=piece.start_ms, end_ms=piece.end_ms)
            for piece in inside
        ]
    return sorted(marks, key=lambda mark: mark.start_ms)
