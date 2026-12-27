"""From words, turns and pieces of speech to a transcript."""

import itertools
from collections.abc import Sequence

from clipforge.engines.speech import assemble
from clipforge.engines.speech.transcribe import fit_to_speech, move_borders
from clipforge.engines.speech.types import Filler, Language, MarkKind, Span, Turn, Word
from clipforge.engines.speech.voice import LONGEST_CLIP_MS, make_clips


def word(text: str, start: int, end: int) -> Word:
    return Word(text=text, start_ms=start, end_ms=end, confidence=0.9)


def spans(*edges: tuple[int, int]) -> list[Span]:
    return [Span(start_ms=start, end_ms=end) for start, end in edges]


def turns(*edges: tuple[int, int, int]) -> list[Turn]:
    return [Turn(speaker=speaker, start_ms=start, end_ms=end) for speaker, start, end in edges]


def segments(words: Sequence[Word], speakers: Sequence[int | None] = ()) -> list[str]:
    chosen = speakers or [0] * len(words)
    return [s.text for s in assemble.build_segments(words, chosen, Language.ENGLISH)]


def test_each_word_gets_the_speaker_who_covers_most_of_it() -> None:
    found = assemble.assign_speakers(
        [word("Hi.", 0, 400), word("Hello.", 900, 1300), word("Late", 1900, 2100)],
        turns((0, 0, 1000), (1, 1000, 1800)),
    )
    # The last word begins 0.1 seconds after the turn. The far away one has nobody.
    assert found == [0, 1, 1]
    assert assemble.assign_speakers([word("Far", 9000, 9100)], turns((0, 0, 1000))) == [None]


def test_a_single_jump_inside_a_sentence_is_repaired() -> None:
    sentence = [word("we", 0, 100), word("make", 120, 300), word("clips", 320, 500)]
    assert assemble.assign_speakers(sentence, turns((0, 0, 110), (1, 110, 310), (0, 310, 500))) == [
        0,
        0,
        0,
    ]
    # A real short answer has a break around it, and stays.
    answer = [word("Right?", 0, 300), word("Yes.", 700, 900), word("Good.", 1300, 1500)]
    found = assemble.assign_speakers(answer, turns((0, 0, 400), (1, 650, 950), (0, 1250, 1600)))
    assert found == [0, 1, 0]


def test_sentences_end_at_full_stops_breaks_and_new_speakers() -> None:
    words = [
        *(word("We", 0, 100), word("start.", 100, 300), word("Then", 450, 600)),
        *(word("we", 600, 700), word("go", 700, 900), word("on", 2100, 2300)),
    ]
    assert segments(words) == ["We start.", "Then we go", "on"]
    assert segments(words[:3], [0, 1, 1]) == ["We", "start.", "Then"]
    # "3.5 times" and "i.e. this" are not the end of a sentence.
    assert segments([word("i.e.", 0, 100), word("this", 110, 300)]) == ["i.e. this"]
    hindi = [word("ठीक", 0, 100), word("है।", 100, 200), word("चलो", 220, 300)]
    assert segments(hindi) == ["ठीक है।", "चलो"]


def test_endless_sentences_are_split() -> None:
    words = [word(f"word{i}", i * 300, i * 300 + 290) for i in range(200)]
    built = assemble.build_segments(words, [0] * 200, Language.ENGLISH)
    assert max(segment.length_ms for segment in built) <= assemble.LONGEST_SEGMENT_MS
    assert " ".join(segment.text for segment in built) == " ".join(w.text for w in words)


def test_fillers_are_marked_in_all_three_languages() -> None:
    def found(text: str, language: Language) -> list[Filler | None]:
        words = [word(t, i, i + 1) for i, t in enumerate(text.split())]
        return assemble.find_fillers(words, language)

    assert found("Um, you know it works", Language.ENGLISH) == [
        *(Filler.SOUND, Filler.WORD, Filler.WORD, None, None)
    ]
    assert found("Matlab yeh achha hai", Language.HINGLISH)[0] == Filler.WORD
    assert found("मतलब, यह अच्छा है", Language.HINDI)[0] == Filler.WORD
    # MATLAB is also a program. In English it is a name.
    assert found("matlab is fast", Language.ENGLISH) == [None, None, None]


def test_silences_and_speech_without_words_are_marked() -> None:
    words = [word("Hello", 1000, 1500), word("again", 4000, 4500)]
    speech = spans((1000, 1500), (2600, 3000), (4000, 4500))
    marks = assemble.find_marks(words, speech, 6000)
    assert [(m.kind, m.start_ms, m.end_ms) for m in marks] == [
        (MarkKind.SILENCE, 0, 1000),
        (MarkKind.SILENCE, 1500, 2600),
        (MarkKind.UNCLEAR, 2600, 3000),
        (MarkKind.SILENCE, 3000, 4000),
        (MarkKind.SILENCE, 4500, 6000),
    ]


def test_word_times_are_corrected_with_the_voice_detector() -> None:
    speech = spans((1000, 2000), (5000, 6000))
    fitted = fit_to_speech(
        [
            word("early", 300, 1400),  # begins in the silence before the speech
            word("long", 1500, 4000),  # lasts into the silence after it
            word("invented", 3200, 3400),  # nobody speaks there, or near it
            word("fine", 5100, 5400),
        ],
        speech,
    )
    assert [(w.text, w.start_ms, w.end_ms) for w in fitted] == [
        ("early", 1000, 1400),
        ("long", 1500, 2000),
        ("fine", 5100, 5400),
    ]


def test_borders_between_words_are_moved_but_not_beside_a_pause() -> None:
    words = [
        word("one", 1000, 1300),
        word("two", 1300, 1360),  # very short, so it keeps half of its length
        word("three", 1360, 1700),
        word("after", 2500, 2900),
    ]
    assert [(w.start_ms, w.end_ms) for w in move_borders(words, 50)] == [
        (1000, 1330),
        (1330, 1410),
        (1410, 1700),
        (2500, 2900),
    ]
    assert move_borders(words, 0) == words


def test_clips_cover_all_speech_once_and_are_never_too_long() -> None:
    speech = spans(*((start, start + 6000) for start in range(1000, 200_000, 7000)))
    clips = make_clips(speech, 210_000)
    assert all(clip.length_ms <= LONGEST_CLIP_MS for clip in clips)
    for piece in speech:
        around = [c for c in clips if c.start_ms <= piece.start_ms and c.end_ms >= piece.end_ms]
        assert len(around) == 1
    for before, after in itertools.pairwise(clips):
        assert before.end_ms <= after.start_ms


def test_a_long_break_starts_a_new_clip() -> None:
    clips = make_clips(spans((100, 2000), (3000, 4000), (9000, 9500)), 9600)
    assert [(clip.start_ms, clip.end_ms) for clip in clips] == [(0, 4200), (8800, 9550)]
