"""Silences and fillers go, words stay."""

import numpy as np
import pytest

from clipforge.engines.edit.cuts import SAFE_MS, find_cuts
from clipforge.engines.edit.levels import SoundLevels, measure
from clipforge.engines.edit.types import Cut, CutKind, EditChoices
from clipforge.engines.speech.types import Filler, Mark, MarkKind, Span, TranscriptWord

CLIP = Span(start_ms=0, end_ms=10_000)


def _word(
    text: str, start: int, end: int, filler: Filler | None = None, confidence: float = 1
) -> TranscriptWord:
    return TranscriptWord(
        text=text, start_ms=start, end_ms=end, filler=filler, confidence=confidence
    )


def _levels(loud: list[tuple[int, int]], quiet: float = -70, voice: float = -20) -> SoundLevels:
    values = np.full(1_000, quiet)
    for start, end in loud:
        values[start // 10 : end // 10] = voice
    return SoundLevels(0, values)


def _find(words: list[TranscriptWord], **more: object) -> list[Cut]:
    marks = more.pop("marks", [])
    levels = more.pop("levels", None)
    return find_cuts(CLIP, words, marks, EditChoices(**more), levels)  # type: ignore[arg-type]


def test_a_long_pause_becomes_a_short_one() -> None:
    words = [_word("Hello.", 200, 700), _word("So", 2_700, 2_900), _word("now", 3_300, 9_700)]
    (cut,) = _find(words)
    assert (cut.kind, cut.is_on) == (CutKind.SILENCE, True)
    # A quarter of a second is left, and more of it behind the first word.
    behind, before = cut.start_ms - 700, 2_700 - cut.end_ms
    assert behind + before == 250
    assert behind > before >= SAFE_MS


def test_the_ends_of_a_clip_are_trimmed() -> None:
    first, last = _find([_word("One", 1_500, 7_000)])
    assert (first.start_ms, first.end_ms) == (0, 1_390)
    assert (last.start_ms, last.end_ms) == (7_280, 10_000)


def test_you_choose_the_limits() -> None:
    words = [_word("a", 0, 1_000), _word("b", 1_600, 9_900)]
    assert _find(words) == []
    (cut,) = _find(words, longest_gap_ms=500, kept_gap_ms=300)
    assert 1_000 + 1_600 - 1_000 - cut.length_ms == 1_300
    (off,) = _find(words, longest_gap_ms=500, shorten_silences=False)
    assert not off.is_on


def test_laughter_is_not_silence() -> None:
    words = [_word("funny!", 0, 1_000), _word("Yes", 4_000, 9_900)]
    speech = [(0, 1_000), (4_000, 9_900)]
    assert len(_find(words, levels=_levels(speech))) == 1
    assert _find(words, levels=_levels([*speech, (1_500, 3_500)], voice=-25)) == []


def test_speech_without_words_is_kept_and_only_suggested() -> None:
    words = [_word("a", 0, 1_000), _word("b", 6_000, 9_900)]
    unclear = Mark(kind=MarkKind.UNCLEAR, start_ms=3_000, end_ms=3_600)
    first, hidden, second = _find(words, marks=[unclear])
    assert (hidden.kind, hidden.is_on) == (CutKind.UNCLEAR, False)
    assert first.end_ms == 3_000 - SAFE_MS
    assert second.start_ms == 3_600 + SAFE_MS


def test_an_um_goes_together_with_the_pause_around_it() -> None:
    words = [
        _word("so", 0, 1_000),
        _word("um,", 1_500, 1_900, Filler.SOUND),
        _word("we", 2_400, 9_900),
    ]
    levels = _levels([(0, 1_000), (1_500, 1_900), (2_400, 9_900)])
    cuts = _find(words, levels=levels)
    assert [cut.kind for cut in cuts] == [CutKind.SILENCE, CutKind.SOUND, CutKind.SILENCE]
    # Together they take away everything but a quarter of a second.
    assert cuts[0].start_ms == 1_140
    assert cuts[0].end_ms >= cuts[1].start_ms
    assert cuts[2].start_ms <= cuts[1].end_ms
    assert cuts[2].end_ms == 2_290


def test_an_um_that_runs_into_the_next_word_is_only_suggested() -> None:
    words = [
        _word("so", 0, 1_000),
        _word("um", 1_000, 1_300, Filler.SOUND),
        _word("we", 1_300, 9_900),
    ]
    (rough,) = _find(words, levels=_levels([(0, 9_900)]))
    assert (rough.is_rough, rough.is_on) == (True, False)
    # With a quiet moment on both sides, it goes. The cut never touches the neighbours.
    (clean,) = _find(words, levels=_levels([(0, 1_000), (1_030, 1_270), (1_300, 9_900)]))
    assert (clean.is_rough, clean.is_on) == (False, True)
    assert clean.start_ms >= 1_000
    assert clean.end_ms <= 1_300


def test_words_that_may_mean_something_are_only_suggested() -> None:
    words = [
        _word("it", 0, 500),
        _word("you", 500, 700, Filler.WORD),
        _word("know", 700, 900, Filler.WORD),
        _word("failed", 900, 9_900),
    ]
    (cut,) = _find(words)
    assert (cut.text, cut.is_on, cut.kind) == ("you know", False, CutKind.WORD)
    (on,) = _find(words, switched=[cut.key])
    assert on.is_on


def test_you_can_keep_a_silence() -> None:
    words = [_word("a", 0, 1_000), _word("b", 3_000, 9_900)]
    (cut,) = _find(words)
    (kept,) = _find(words, switched=[cut.key])
    assert not kept.is_on


def test_a_clip_without_words_has_no_cuts() -> None:
    assert _find([]) == []


def test_levels_are_measured_in_decibels() -> None:
    rate = 16_000
    tone = np.sin(2 * np.pi * 300 * np.arange(rate) / rate)
    sound = np.concatenate([np.zeros(rate), tone * 0.5, np.zeros(rate)])
    levels = measure(sound, rate, start_ms=5_000)
    assert levels.typical([(6_100, 6_900)]) == pytest.approx(-9, abs=0.2)
    assert levels.loud_part(5_100, 5_900) == -90
    moment, level = levels.quietest(6_500, 7_200)
    assert (moment > 7_000, level) == (True, -90)
