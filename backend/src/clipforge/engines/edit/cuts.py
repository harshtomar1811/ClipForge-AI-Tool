"""Finds silences and fillers that can be left out without hurting the speech.

What you delete yourself is cut here as well, with the same care. Three rules protect the
words:

1. A cut never lies inside a word that stays.
2. In a silence, some quiet time stays beside both words. It also sounds more natural.
3. A filler goes only if there is a quiet moment on both of its sides. People often say
   "soumI think" in one breath, and then nobody could cut the "um" out without a trace.
   Such a cut is only suggested.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from clipforge.engines.edit.levels import SoundLevels
from clipforge.engines.edit.types import Cut, CutKind, EditChoices
from clipforge.engines.speech.types import Filler, Mark, MarkKind, Span, TranscriptWord

# At least this much stays beside each word.
SAFE_MS = 80
# More of the pause belongs behind a word than before the next one: words fade out, but
# they begin suddenly.
_BEHIND = 0.56

# Cutting less than this is not worth a jump in the picture.
_SHORTEST_CUT_MS = 120

# How far a filler's own borders may be moved to find a quiet moment.
_SEARCH_MS = 80
# A moment this much below the speech is quiet enough for a cut.
_QUIET_DB = 9.0
_SILENT_DB = -90.0
# A pause that is louder than this below the speech holds something: laughter, music.
_FULL_PAUSE_DB = 14.0


@dataclass(frozen=True, slots=True)
class _Rules:
    longest: int
    behind: int
    before: int


def find_cuts(
    clip: Span,
    words: Sequence[TranscriptWord],
    marks: Sequence[Mark],
    choices: EditChoices,
    levels: SoundLevels | None = None,
) -> list[Cut]:
    """Everything that could be left out, in order. `is_on` says what will be."""
    inside = [w for w in words if w.end_ms > clip.start_ms and w.start_ms < clip.end_ms]
    kept = max(2 * SAFE_MS, choices.kept_gap_ms)
    behind = max(SAFE_MS, round(kept * _BEHIND))
    rules = _Rules(choices.longest_gap_ms, behind, max(SAFE_MS, kept - behind))
    speech = levels.typical([(w.start_ms, w.end_ms) for w in inside]) if levels else 0.0

    own = list(_find_removed(clip, inside, choices.removed, levels, speech))
    deleted = {id(word) for _, group in own for word in group}
    inside = [w for w in inside if id(w) not in deleted]
    if not inside:
        return [cut for cut, _ in own]
    fillers = list(_find_fillers(inside, levels, speech))
    # A filler that goes makes one longer pause out of two.
    going = [f for f in fillers if choices.remove_fillers and not f[0].is_rough]
    gone = {id(word) for _, group in going for word in group}
    staying = [w for w in inside if id(w) not in gone]

    beside = [cut for cut, _ in (*own, *going)]
    cuts = [cut for cut, _ in own]
    cuts += list(_find_silences(clip, staying, marks, beside, rules, levels, speech))
    cuts += [cut for cut, _ in fillers]
    cuts += _find_words(inside)
    cuts += [
        Cut(start_ms=mark.start_ms, end_ms=mark.end_ms, kind=CutKind.UNCLEAR, is_on=False)
        for mark in marks
        if mark.kind == MarkKind.UNCLEAR
        and clip.start_ms <= mark.start_ms
        and mark.end_ms <= clip.end_ms
    ]
    return [_decide(cut, choices) for cut in sorted(cuts, key=lambda cut: cut.start_ms)]


def _decide(cut: Cut, choices: EditChoices) -> Cut:
    match cut.kind:
        case CutKind.SILENCE:
            is_on = choices.shorten_silences
        case CutKind.SOUND:
            is_on = choices.remove_fillers and not cut.is_rough
        case CutKind.OWN:
            return cut
        case _:
            is_on = False
    if cut.key in choices.switched:
        is_on = not is_on
    return cut.model_copy(update={"is_on": is_on})


def _find_silences(
    clip: Span,
    words: Sequence[TranscriptWord],
    marks: Sequence[Mark],
    fillers: Sequence[Cut],
    rules: _Rules,
    levels: SoundLevels | None,
    speech: float,
) -> Iterator[Cut]:
    """Long pauses become short ones."""
    if not words:
        return
    unclear = [mark for mark in marks if mark.kind == MarkKind.UNCLEAR]
    pauses = [(clip.start_ms, words[0].start_ms, 0, rules.before)]
    end = words[0].end_ms
    for word in words[1:]:
        pauses.append((end, word.start_ms, rules.behind, rules.before))
        end = max(end, word.end_ms)
    # After the last word, a clip may breathe a little longer.
    pauses.append((end, clip.end_ms, 2 * rules.behind, 0))

    for start, stop, behind, before in pauses:
        if stop - start <= rules.longest:
            continue
        for a, b in _without(start + behind, stop - before, unclear, SAFE_MS):
            if b - a < _SHORTEST_CUT_MS:
                continue
            # The filler inside has its own cut. Here, only the quiet around it counts.
            for c, d in _without(a, b, fillers, 0):
                if d <= c or (levels and levels.loud_part(c, d) > speech - _FULL_PAUSE_DB):
                    continue  # Laughter, applause or music. That is not silence.
                yield Cut(start_ms=c, end_ms=d, kind=CutKind.SILENCE)


def _without(
    start: int, end: int, holes: Sequence[Span], distance: int
) -> Iterator[tuple[int, int]]:
    for hole in sorted(holes, key=lambda hole: hole.start_ms):
        if hole.end_ms <= start or hole.start_ms >= end:
            continue
        yield start, hole.start_ms - distance
        start = hole.end_ms + distance
    yield start, end


def _middle(word: Span) -> float:
    return (word.start_ms + word.end_ms) / 2


def _find_removed(
    clip: Span,
    words: Sequence[TranscriptWord],
    removed: Sequence[Span],
    levels: SoundLevels | None,
    speech: float,
) -> Iterator[tuple[Cut, Sequence[TranscriptWord]]]:
    """The pieces that you took out. A word goes if its middle lies in one of them."""
    for span in _join(clip, words, removed):
        group = [w for w in words if span.start_ms <= _middle(w) < span.end_ms]
        before = [w.end_ms for w in words if _middle(w) < span.start_ms]
        after = [w.start_ms for w in words if _middle(w) >= span.end_ms]
        # A word that goes, goes completely.
        start_ms = min([span.start_ms, *(w.start_ms for w in group)])
        end_ms = max([span.end_ms, *(w.end_ms for w in group)])
        is_rough = False
        # The words beside it stay complete.
        lowest = max(before, default=clip.start_ms)
        highest = min(after, default=clip.end_ms)
        if group:
            if levels:
                reach = min(_SEARCH_MS, (end_ms - start_ms) // 3)
                first, left = levels.quietest(max(lowest, start_ms - _SEARCH_MS), start_ms + reach)
                last, right = levels.quietest(end_ms - reach, min(highest, end_ms + _SEARCH_MS))
                loud = [level for level, near in ((left, before), (right, after)) if near]
                quiet = speech - _QUIET_DB
                is_rough = max(loud, default=_SILENT_DB) > quiet
                # Where nothing is quiet, the border of the word is the best guess.
                start_ms = first if left <= quiet else start_ms
                end_ms = last if right <= quiet else end_ms
            # Without its first or last words, a clip begins or ends with the next ones.
            start_ms = start_ms if before else clip.start_ms
            end_ms = end_ms if after else clip.end_ms
        start_ms, end_ms = max(lowest, start_ms), min(highest, end_ms)
        if end_ms <= start_ms:
            continue
        text = " ".join(word.text for word in group)
        cut = Cut(start_ms=start_ms, end_ms=end_ms, kind=CutKind.OWN, text=text, is_rough=is_rough)
        yield cut, group


def _join(clip: Span, words: Sequence[Span], removed: Sequence[Span]) -> list[Span]:
    """Neighbours become one piece: you deleted two words, one after the other."""
    pieces: list[Span] = []
    for span in sorted(removed, key=lambda span: (span.start_ms, span.end_ms)):
        start, end = max(clip.start_ms, span.start_ms), min(clip.end_ms, span.end_ms)
        if end <= start:
            continue
        if pieces:
            last = pieces[-1]
            both = [any(p.start_ms <= _middle(w) < p.end_ms for w in words) for p in (last, span)]
            between = any(last.end_ms <= _middle(w) < start for w in words)
            if start <= last.end_ms or (all(both) and not between):
                pieces[-1] = Span(start_ms=last.start_ms, end_ms=max(last.end_ms, end))
                continue
        pieces.append(Span(start_ms=start, end_ms=end))
    return pieces


def _groups(words: Sequence[TranscriptWord], kind: Filler) -> Iterator[tuple[int, int]]:
    """Fillers often come in pairs: "um, uh"."""
    index = 0
    while index < len(words):
        end = index
        while end < len(words) and words[end].filler == kind:
            end += 1
        if end > index:
            yield index, end
        index = max(end, index + 1)


def _find_fillers(
    words: Sequence[TranscriptWord], levels: SoundLevels | None, speech: float
) -> Iterator[tuple[Cut, Sequence[TranscriptWord]]]:
    for first, end in _groups(words, Filler.SOUND):
        group = words[first:end]
        start_ms, end_ms = group[0].start_ms, group[-1].end_ms
        # The words beside it, and never a step into them.
        lowest = words[first - 1].end_ms if first else start_ms
        highest = words[end].start_ms if end < len(words) else end_ms
        is_rough = False
        if levels:
            reach = min(_SEARCH_MS, (end_ms - start_ms) // 3)
            start_ms, left = levels.quietest(max(lowest, start_ms - _SEARCH_MS), start_ms + reach)
            end_ms, right = levels.quietest(end_ms - reach, min(highest, end_ms + _SEARCH_MS))
            is_rough = max(left, right) > speech - _QUIET_DB
        if end_ms - start_ms < _SHORTEST_CUT_MS:
            continue
        text = " ".join(word.text for word in group)
        cut = Cut(
            start_ms=max(lowest, start_ms),
            end_ms=min(highest, end_ms) if highest > start_ms else end_ms,
            kind=CutKind.SOUND,
            text=text,
            is_rough=is_rough,
        )
        yield cut, group


def _find_words(words: Sequence[TranscriptWord]) -> Iterator[Cut]:
    for first, end in _groups(words, Filler.WORD):
        text = " ".join(word.text for word in words[first:end])
        start_ms, end_ms = words[first].start_ms, words[end - 1].end_ms
        if end_ms - start_ms >= _SHORTEST_CUT_MS:
            yield Cut(start_ms=start_ms, end_ms=end_ms, kind=CutKind.WORD, text=text, is_on=False)
