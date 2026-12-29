"""From your choices to a plan: the borders of the clip and its layouts."""

import wave
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from clipforge.engines.edit.levels import PEAK_STEP_MS, read_peaks
from clipforge.engines.edit.plan import fit_parts, make_plan
from clipforge.engines.edit.types import EditChoices
from clipforge.engines.speech.types import Segment, Span, TranscriptWord
from clipforge.engines.vision.types import Layout, Part, Point, Reason, Window

WINDOW = Window(width=0.3, height=1, points=[Point(time_ms=0, x=0.2, y=0)])


def _part(start: int, end: int) -> Part:
    return Part(
        start_ms=start,
        end_ms=end,
        layout=Layout.SINGLE,
        reason=Reason.SPEAKER,
        windows=[WINDOW],
    )


def _shape(parts: list[Part]) -> list[tuple[int, int, str]]:
    return [(part.start_ms, part.end_ms, part.layout.value) for part in parts]


def test_a_shorter_clip_uses_the_layouts_inside() -> None:
    parts = [_part(0, 4_000), _part(4_000, 9_000), _part(9_000, 12_000)]
    assert _shape(fit_parts(parts, Span(start_ms=5_000, end_ms=10_000))) == [
        (5_000, 9_000, "single"),
        (9_000, 10_000, "single"),
    ]


def test_a_longer_clip_shows_everything_where_nobody_looked_for_faces() -> None:
    parts = [_part(5_000, 9_000)]
    assert _shape(fit_parts(parts, Span(start_ms=3_000, end_ms=11_000))) == [
        (3_000, 5_000, "fit"),
        (5_000, 9_000, "single"),
        (9_000, 11_000, "fit"),
    ]
    assert _shape(fit_parts([], Span(start_ms=0, end_ms=2_000))) == [(0, 2_000, "fit")]


def test_words_outside_of_the_new_borders_are_gone() -> None:
    words = [
        TranscriptWord(text=str(i), start_ms=i * 1_000, end_ms=i * 1_000 + 900, confidence=1)
        for i in range(10)
    ]
    segment = Segment(start_ms=0, end_ms=9_900, speaker=0, text="", confidence=1, words=words)
    plan = make_plan(
        Span(start_ms=2_000, end_ms=5_000),
        size=(1920, 1080),
        segments=[segment],
        marks=[],
        parts=[_part(0, 10_000)],
        headlines=[],
        style=None,
        choices=EditChoices(),
    )
    assert [word.text for word in plan.words] == ["2", "3", "4"]
    assert (plan.start_ms, plan.end_ms) == (2_000, 5_000)


@pytest.mark.parametrize(
    "wrong",
    [
        {"start_ms": 1_000, "end_ms": 1_900},
        {"start_ms": -5},
        {"removed": [{"start_ms": 500, "end_ms": 500}]},
        {"look": {"colour": "red"}},
    ],
)
def test_choices_that_make_no_clip_are_refused(wrong: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EditChoices.model_validate(wrong)


def test_waves_show_how_loud_every_moment_is(tmp_path: Path) -> None:
    path = tmp_path / "sound.wav"
    samples = np.zeros(16_000 * 3, "<i2")
    samples[16_000:32_000] = 16_384  # Half of the highest value, for one second.
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 16_000, 0, "NONE", ""))
        file.writeframes(samples.tobytes())
    peaks = read_peaks(path, 500, 2_500)
    assert len(peaks) == 2_000 // PEAK_STEP_MS
    assert set(peaks[:25]) == {0}
    assert set(peaks[25:75]) == {50}
    # Behind the end there is nothing.
    assert read_peaks(path, 2_900, 9_000) == [0] * 5
    assert read_peaks(path, 20_000, 30_000) == []
