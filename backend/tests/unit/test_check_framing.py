"""The framing check must notice mistakes, not only confirm what is right."""

from pathlib import Path

import pytest

from clipforge.engines.speech.types import RunReport, Turn
from clipforge.engines.vision.types import (
    FramingFile,
    Layout,
    Part,
    Point,
    Reason,
    Shot,
    Window,
)
from clipforge.jobs.stages.framing import CutData, ShotsFile
from clipforge.tools.check_framing import RATE, Report, compare, the_show
from clipforge.tools.drawn_people import DrawnFilm

CUTS = [7_000, 19_000, 23_480, 37_960, 42_960]
LENGTH = 48_960


@pytest.fixture
def film() -> DrawnFilm:
    """The film of the check, without drawing it. One person speaks in the second take."""
    return DrawnFilm(
        path=Path("show.mp4"),
        rate=RATE,
        length_ms=LENGTH,
        cuts=[cut * RATE // 1000 for cut in CUTS],
        takes=the_show(),
        turns=[Turn(speaker=1, start_ms=8_000, end_ms=18_000)],
    )


def _framing(parts: list[Part]) -> FramingFile:
    return FramingFile(
        start_ms=0,
        end_ms=LENGTH,
        width=1280,
        height=720,
        shots=[Shot(start_ms=0, end_ms=LENGTH, is_screen=False)],
        tracks=[],
        people=0,
        voice_of={},
        parts=parts,
        run=RunReport(model="none", device="Processor", seconds=1),
    )


def _single(start: int, end: int, left: float, reason: Reason = Reason.SPEAKER) -> Part:
    window = Window(width=0.3164, height=1, points=[Point(time_ms=start, x=left, y=0)])
    return Part(start_ms=start, end_ms=end, layout=Layout.SINGLE, reason=reason, windows=[window])


def _results(film: DrawnFilm, cuts: list[int], parts: list[Part]) -> dict[str, tuple[str, bool]]:
    report = Report()
    found = ShotsFile(duration_ms=LENGTH, cuts=[CutData(time_ms=cut, score=1) for cut in cuts])
    compare(film, found, _framing(parts), report)
    rows = [[cell.strip() for cell in row.split("|")[1:-1]] for row in report.rows]
    assert report.failed == any(row[3] == "Failed" for row in rows)
    return {row[0]: (row[1], row[3] == "Passed") for row in rows}


def test_one_window_in_the_middle_fails(film: DrawnFilm) -> None:
    results = _results(film, [7_000, 12_000], [_single(0, LENGTH, 0.34)])
    assert results["Camera cuts"] == ("1 of 5 found, 1 wrong", False)
    assert results["No window moves across a cut"] == ("no", False)
    share, passed = results["One person: the whole face is visible"]
    assert (float(share.rstrip("%")) < 90, passed) == (True, False)
    assert results["Two people: the speaker is visible"] == ("0.0%", False)
    assert results["Slide with a presenter"] == ("single", False)
    assert results["A voice without a visible speaker"] == ("not marked, single", False)


def test_a_good_plan_passes(film: DrawnFilm) -> None:
    whole = {"layout": Layout.FIT, "windows": []}
    parts = [
        Part(start_ms=0, end_ms=7_000, reason=Reason.NO_FACE, **whole),
        _single(7_000, 19_000, 0.58),
        _single(19_000, 23_480, 0.34),
        _single(23_480, 37_960, 0.5),
        Part(start_ms=37_960, end_ms=42_960, reason=Reason.NO_FACE, **whole),
        Part(start_ms=42_960, end_ms=LENGTH, reason=Reason.UNCLEAR, **whole),
    ]
    results = _results(film, [7_040, *CUTS[1:]], [*parts])
    # A cut that is one picture late is still right, but no part begins there.
    assert results.pop("No window moves across a cut") == ("no", False)
    assert all(passed for _, passed in results.values()), results
