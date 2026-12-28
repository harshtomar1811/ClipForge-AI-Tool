"""Short lines, on time, in the right place, and nothing but text."""

from fractions import Fraction
from itertools import pairwise

import pytest

from clipforge.engines.edit.ass import arrange_headline, escape, write_ass
from clipforge.engines.edit.captions import SIDE_MARGIN, USABLE_WIDTH, make_captions
from clipforge.engines.edit.fonts import load_font
from clipforge.engines.edit.plan import find_strong_words, find_zooms
from clipforge.engines.edit.styles import BUILT_IN, CaptionStyle, FontName
from clipforge.engines.edit.text import drawable, for_captions
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import Cut, CutKind, EditPlan, Headline, PlanWord
from clipforge.engines.vision.types import Layout, Part, Point, Reason, Window

WINDOW = Window(width=81 / 256, height=1, points=[Point(time_ms=0, x=0.3, y=0)])
STYLES = [style for _, style in BUILT_IN.values()]


def _part(start: int, end: int, layout: Layout = Layout.SINGLE) -> Part:
    windows = [] if layout == Layout.FIT else [WINDOW] * (2 if layout == Layout.SPLIT else 1)
    return Part(start_ms=start, end_ms=end, layout=layout, reason=Reason.MANUAL, windows=windows)


def _plan(text: str, style: CaptionStyle | None = STYLES[0], **more: object) -> EditPlan:
    words = [
        PlanWord(start_ms=400 * i, end_ms=400 * i + 380, text=word, speaker=0)
        for i, word in enumerate(text.split())
    ]
    values = {
        "start_ms": 0,
        "end_ms": 60_000,
        "width": 1920,
        "height": 1080,
        "parts": [_part(0, 60_000)],
        "words": words,
        "captions": style,
        **more,
    }
    return EditPlan.model_validate(values)


def _time(plan: EditPlan) -> TimeMap:
    return TimeMap(plan, [cut for cut in plan.cuts if cut.is_on], Fraction(25))


def _texts(plan: EditPlan) -> list[str]:
    return [" ".join(w.text for w in line.words) for line in make_captions(plan, _time(plan))]


@pytest.mark.parametrize("style", STYLES)
def test_lines_are_short_and_fit(style: CaptionStyle) -> None:
    text = "this is how one long sentence with a few complicated explanations looks like today"
    plan = _plan(text, style)
    lines = make_captions(plan, _time(plan))
    font = load_font(style.font)
    for line in lines:
        assert 2 <= len(line.words) <= style.most_words
        assert len(line.rows) <= 2
        for row in line.rows:
            width = font.width(" ".join(word.text for word in row)) * style.size * line.scale
            assert width <= USABLE_WIDTH * 9 / 16 + 1e-6
    assert [w.text.lower() for line in lines for w in line.words] == text.split()


def test_a_very_long_word_gets_smaller_and_not_wider() -> None:
    plan = _plan("Donaudampfschifffahrtsgesellschaft")
    (line,) = make_captions(plan, _time(plan))
    assert 0.3 < line.scale < 0.8


def test_a_line_ends_with_the_sentence_the_speaker_and_the_pause() -> None:
    assert _texts(_plan("Stop. Go on now")) == ["STOP", "GO ON NOW"]
    plan = _plan("one two three four")
    words = [
        word.model_copy(update={"speaker": index // 2}) for index, word in enumerate(plan.words)
    ]
    assert _texts(plan.model_copy(update={"words": words})) == ["ONE TWO", "THREE FOUR"]
    late = [
        word.model_copy(update={"start_ms": word.start_ms + 900, "end_ms": word.end_ms + 900})
        for word in plan.words[2:]
    ]
    pause = plan.model_copy(update={"words": [*plan.words[:2], *late]})
    assert _texts(pause) == ["ONE TWO", "THREE FOUR"]


def test_captions_follow_the_cuts() -> None:
    cut = Cut(start_ms=400, end_ms=800, kind=CutKind.SOUND, text="um")
    plan = _plan("so um we begin", cuts=[cut])
    (line,) = make_captions(plan, _time(plan))
    assert [word.text for word in line.words] == ["SO", "WE", "BEGIN"]
    assert [word.start_ms for word in line.words] == [0, 400, 800]


def test_a_very_short_word_does_not_disappear() -> None:
    plan = _plan("we did it")
    words = [
        plan.words[0],
        plan.words[1].model_copy(update={"end_ms": 505, "start_ms": 500}),
        plan.words[2],
    ]
    assert _texts(plan.model_copy(update={"words": words})) == ["WE DID IT"]


def test_lines_never_overlap_and_do_not_blink() -> None:
    plan = _plan("a few words that follow each other quickly. And then some more of them")
    lines = make_captions(plan, _time(plan))
    for line, following in pairwise(lines):
        assert line.end_ms == following.start_ms
    assert lines[-1].end_ms == pytest.approx(lines[-1].words[-1].end_ms + 450)


def test_the_place_depends_on_the_layout() -> None:
    parts = [
        _part(0, 1_200),
        _part(1_200, 2_400, Layout.SPLIT),
        _part(2_400, 60_000, Layout.FIT),
    ]
    plan = _plan("one two three four five six seven eight nine", parts=parts)
    lines = make_captions(plan, _time(plan))
    assert lines[0].position == STYLES[0].position
    assert lines[1].position is None
    # Below the whole picture, which ends at 66% of the height.
    size = STYLES[0].size * load_font(STYLES[0].font).line_height
    assert lines[2].position is not None
    assert lines[2].position - size > 0.658


def test_nothing_in_a_transcript_can_become_a_command() -> None:
    evil = r"{\b1}bold {\pos(0,0)}away new\Nline"
    text = write_ass(_plan(evil), _time(_plan(evil)))
    events = [line for line in text.splitlines() if line.startswith("Dialogue")]
    assert events
    for event in events:
        assert "\\pos" not in event.lower()
        assert "\\b1" not in event.lower()
        assert event.count("{") == event.count("}")
    assert escape("a{b}\\N\nc\u2028") == "a(b)/N c "


def test_words_light_up_one_after_the_other() -> None:
    plan = _plan("we did it", STYLES[1])
    events = [
        line for line in write_ass(plan, _time(plan)).splitlines() if line.startswith("Dialogue")
    ]
    assert [event.split(",")[1:3] for event in events] == [
        ["0:00:00.00", "0:00:00.40"],
        ["0:00:00.40", "0:00:00.80"],
        ["0:00:00.80", "0:00:01.63"],
    ]
    # #B9A8FF, written backwards as blue, green, red.
    assert all("{\\1c&HFFA8B9&}" in event for event in events)


def test_no_captions_and_no_headline_is_an_empty_file() -> None:
    plan = _plan("hello", None)
    assert write_ass(plan, _time(plan)) == ""
    with_headline = plan.model_copy(update={"headline": Headline(text="Hi there", seconds=2)})
    assert "0:00:02.00,Headline" in write_ass(with_headline, _time(plan))


def test_a_headline_can_stay_until_the_end() -> None:
    plan = _plan("hello", None, headline=Headline(text="Hi 😀 there", seconds=0))
    text = write_ass(plan, _time(plan))
    assert "0:01:00.00,Headline" in text
    assert "Hi there" in text


@pytest.mark.parametrize("name", list(FontName))
def test_headlines_are_balanced(name: FontName) -> None:
    font = load_font(name)
    words = [
        "Boss",
        "ne",
        "laptop",
        "band",
        "kiya,",
        "par",
        "300",
        "customers",
        "ne",
        "reply",
        "kiya",
    ]
    rows, scale = arrange_headline(words, font)
    assert " ".join(rows).split() == words
    assert 2 <= len(rows) <= 3
    assert scale >= 0.85
    rows, scale = arrange_headline(["short"], font)
    assert (rows, scale) == (["short"], 1.0)


def test_text_for_the_picture() -> None:
    bold, calm = STYLES[0], STYLES[1]
    font = load_font(bold.font)
    assert for_captions("“Really?”", bold, font) == "REALLY?"
    assert for_captions("3.5,", bold, font) == "3.5"
    assert for_captions("है।", bold, font) == "है"
    assert for_captions("yes,", calm, font) == "yes,"
    assert for_captions("...", bold, font) == ""
    assert drawable("wow 🎉\tnice\u0007", font) == "wow nice"
    # Invisible joiners shape Hindi letters, so they stay.
    assert drawable("क्\u200dष", font) == "क्\u200dष"


@pytest.mark.parametrize("name", list(FontName))
def test_every_font_has_all_letters(name: FontName) -> None:
    font = load_font(name)
    letters = "ABCXYZabcxyz0123456789₹%$€?!.,'\"-–कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहािीुूेैोौंःँ़्।"  # noqa: RUF001
    assert [letter for letter in letters if not font.knows(letter)] == []
    assert SIDE_MARGIN < 0.2


def test_the_words_of_the_headline_are_the_important_ones() -> None:
    said = [
        "well",
        "I",
        "lost",
        "everything",
        "on",
        "the",
        "best",
        "day",
        "of",
        "my",
        "business",
        "when",
        "412",
        "loaves",
        "were",
        "gone",
    ]
    strong = find_strong_words(said, ["The baker lost everything in his business"])
    assert {said[i] for i in strong} == {"lost", "everything", "business", "412"}
    # If nearly all words are important, none of them is.
    assert find_strong_words(["lost", "everything"], ["Lost everything"]) == set()


def test_zooms_are_rare_and_stay_inside_their_layout() -> None:
    parts = [_part(0, 10_000), _part(10_000, 20_000, Layout.FIT), _part(20_000, 40_000)]
    words = [
        PlanWord(start_ms=1_000 * i, end_ms=1_000 * i + 300, text="x", is_strong=True)
        for i in range(40)
    ]
    zooms = find_zooms(parts, words)
    assert [zoom.start_ms for zoom in zooms] == [0, 20_000, 29_700]
    assert all(b.start_ms - a.until_ms >= 6_000 for a, b in pairwise(zooms))


def test_a_clip_without_words_has_no_captions() -> None:
    plan = _plan("")
    assert make_captions(plan, _time(plan)) == []
    assert write_ass(plan, _time(plan)) == ""
