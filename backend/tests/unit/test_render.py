"""Picture and sound of finished clips, with films whose every moment is known."""

import shutil
import subprocess
import sys
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from clipforge.engines.edit.styles import BUILT_IN
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import Cut, CutKind, EditPlan, Headline, PlanWord, Zoom
from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools, ffmpeg, ffprobe
from clipforge.engines.render import video as video_module
from clipforge.engines.render.graph import (
    _broken_line,
    _even_span,
    describe_colours,
    find_branches,
)
from clipforge.engines.render.sound import JOIN_MS, RATE, cut_sound, limit, measure_loudness
from clipforge.engines.render.types import Colours, Quality, Size, SourceVideo
from clipforge.engines.render.video import Render, graph_option, read_colours
from clipforge.engines.speech.types import Span
from clipforge.engines.vision.check_video import make_vertical, part_at
from clipforge.engines.vision.frames import Film, read_pictures
from clipforge.engines.vision.types import Layout, Part, Point, Reason, Window
from clipforge.tools.measure_render import make_beeper, measure_sync

TOOLS = Tools()
SMALL = Size(270, 480)
SOURCE = Size(640, 360)


@pytest.fixture(scope="module")
def beeper(tmp_path_factory: pytest.TempPathFactory) -> SourceVideo:
    path = tmp_path_factory.mktemp("beeper") / "it's 100% ünï [1].mp4"
    return make_beeper(TOOLS, path, 12, size=SOURCE, rate=Fraction(25))


def _part(start: int, end: int, layout: Layout, *windows: Window) -> Part:
    return Part(
        start_ms=start, end_ms=end, layout=layout, reason=Reason.MANUAL, windows=list(windows)
    )


def _window(width: float, height: float, *points: tuple[int, float, float]) -> Window:
    return Window(
        width=width, height=height, points=[Point(time_ms=t, x=x, y=y) for t, x, y in points]
    )


FULL = 81 / 256
PARTS = [
    _part(0, 3_000, Layout.SINGLE, _window(FULL, 1, (0, 0.0, 0), (1_200, 0.1, 0), (3_000, 0.6, 0))),
    _part(3_000, 5_000, Layout.FIT),
    _part(
        5_000,
        8_000,
        Layout.SPLIT,
        _window(0.45, 0.45 * 128 / 81, (0, 0.02, 0.1)),
        _window(0.45, 0.45 * 128 / 81, (0, 0.5, 0.2)),
    ),
    _part(8_000, 12_000, Layout.CENTRE, _window(FULL / 2, 0.5, (0, 0.4, 0.3))),
]


def _plan(**more: Any) -> EditPlan:
    values = {
        "start_ms": 480,
        "end_ms": 11_600,
        "width": SOURCE.width,
        "height": SOURCE.height,
        "parts": PARTS,
        "loudness": None,
        **more,
    }
    return EditPlan.model_validate(values)


CUTS = [
    Cut(start_ms=1_310, end_ms=1_777, kind=CutKind.SILENCE),
    Cut(start_ms=4_321, end_ms=5_512, kind=CutKind.SOUND),
    Cut(start_ms=9_200, end_ms=9_900, kind=CutKind.SILENCE),
    Cut(start_ms=2_100, end_ms=2_900, kind=CutKind.WORD, is_on=False),
]


def _render(folder: Path, plan: EditPlan, source: SourceVideo) -> tuple[Render, Path, Any]:
    work = folder / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    drawing = Render(TOOLS, plan, source, SMALL, work)
    output = folder / "out.mp4"
    return drawing, output, drawing.write(output, Quality.FAST, lambda *_: None)


def _pictures(path: Path, size: Size, rate: Fraction = Fraction(25)) -> list[np.ndarray]:
    film = Film(path, size.width, size.height, rate)
    return list(read_pictures(TOOLS, film, size=(size.width, size.height)))


def test_every_picture_is_the_right_one(tmp_path: Path, beeper: SourceVideo) -> None:
    """Compared with a second, independent way to draw the vertical picture."""
    plan = _plan(cuts=CUTS)
    drawing, output, made = _render(tmp_path, plan, beeper)
    original = _pictures(beeper.path, SOURCE)
    finished = _pictures(output, SMALL)
    assert len(finished) == made.pictures == drawing.time.pictures
    for piece in drawing.time.pieces:
        for step in range(piece.count):
            number = piece.first + step
            time = number * 40.0
            part = part_at(PARTS, time)
            wanted = make_vertical(original[number], part, time, (SMALL.width, SMALL.height))
            shown = finished[piece.place + step]
            if part.layout == Layout.FIT:  # Both blur the background, but not equally.
                wanted, shown = wanted[165:315], shown[165:315]
            difference = np.abs(cv2.blur(wanted, (5, 5)).astype(int) - cv2.blur(shown, (5, 5)))
            assert difference.mean() < 6, (number, part.layout)


def test_sound_and_picture_stay_together(tmp_path: Path, beeper: SourceVideo) -> None:
    drawing, output, made = _render(tmp_path, _plan(cuts=CUTS, loudness=-14.0), beeper)
    sync = measure_sync(TOOLS, output, SMALL, drawing.time)
    assert len(sync.flashes) >= 7
    assert max(map(abs, sync.flashes)) < 1
    assert max(map(abs, sync.beeps)) < 2
    assert made.loudness_after == pytest.approx(-14, abs=1)
    assert abs(made.duration_ms - drawing.time.length_ms) <= 40


def test_the_same_plan_gives_the_same_clip(tmp_path: Path, beeper: SourceVideo) -> None:
    results = [_render(tmp_path, _plan(cuts=CUTS), beeper)[2] for _ in range(2)]
    assert results[0].pictures == results[1].pictures
    assert results[0].duration_ms == results[1].duration_ms


def test_a_zoom_comes_closer_and_goes_back(tmp_path: Path, beeper: SourceVideo) -> None:
    part = _part(0, 12_000, Layout.CENTRE, _window(FULL, 1, (0, 0.35, 0)))
    still = _plan(parts=[part])
    zoom = Zoom(start_ms=2_000, end_ms=4_000, until_ms=6_000, factor=1.2)
    a = _pictures(_render(tmp_path, still, beeper)[1], SMALL)
    b = _pictures(_render(tmp_path, still.model_copy(update={"zooms": [zoom]}), beeper)[1], SMALL)

    def at(ms: int) -> int:
        return (ms - 480) // 40

    # Enlarged by hand, around the eyes.
    move = np.array([[1 / 1.2, 0, 135 * (1 - 1 / 1.2)], [0, 1 / 1.2, 172.8 * (1 - 1 / 1.2)]])
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    closer = cv2.warpAffine(a[at(5_400)], move, (SMALL.width, SMALL.height), flags=flags)
    assert np.abs(cv2.blur(closer, (5, 5)).astype(int) - cv2.blur(b[at(5_400)], (5, 5))).mean() < 4
    assert np.abs(a[at(5_400)].astype(int) - b[at(5_400)]).mean() > 8
    for ms in (1_000, 9_000):
        assert np.abs(a[at(ms)].astype(int) - b[at(ms)]).mean() < 2


def test_one_picture_looks_like_the_export(tmp_path: Path, beeper: SourceVideo) -> None:
    words = [PlanWord(start_ms=300 * i, end_ms=300 * i + 280, text=f"w{i}") for i in range(2, 38)]
    plan = _plan(
        cuts=CUTS, words=words, captions=BUILT_IN["bold"][1], headline=Headline(text="Hello")
    )
    drawing, output, _ = _render(tmp_path, plan, beeper)
    finished = _pictures(output, SMALL)
    for at_ms in (0, 700, 3_333, 5_000, 8_000, 99_999):
        path = tmp_path / "picture.jpg"
        time_ms = drawing.write_picture(path, at_ms)
        number = round(time_ms / 40)
        assert number == min(at_ms // 40, len(finished) - 1)
        picture = cv2.imread(str(path))
        assert picture.shape == (480, 270, 3)
        assert np.abs(picture.astype(int) - finished[number]).mean() < 5


def test_captions_are_drawn_from_a_strange_folder(tmp_path: Path, beeper: SourceVideo) -> None:
    # Windows allows no colon in a name, but there every full path has one, as in C:\Users.
    colon = "" if sys.platform == "win32" else ":"
    folder = tmp_path / f"it's, a [folder]; 50%{colon} नमस्ते"
    folder.mkdir()
    words = [PlanWord(start_ms=600, end_ms=11_000, text="HELLO")]
    plain = _render(folder, _plan(), beeper)[1]
    before = _pictures(plain, SMALL)[50]
    after = _pictures(
        _render(folder, _plan(words=words, captions=BUILT_IN["bold"][1]), beeper)[1], SMALL
    )[50]
    difference = np.abs(before.astype(int) - after).mean(axis=(1, 2))
    # At 72% of the height, and nowhere else.
    assert difference[300:350].max() > 20
    assert difference[:280].max() < 6


def test_no_name_of_a_program_and_no_trace_of_the_original(
    tmp_path: Path, beeper: SourceVideo
) -> None:
    _, output, _ = _render(tmp_path, _plan(), beeper)
    answer = ffprobe(TOOLS, output, ["-show_format", "-show_streams"], timeout=30)
    assert not {"title", "comment", "artist"} & set(answer["format"].get("tags", {}))
    video, sound = answer["streams"]
    assert (video["codec_name"], video["pix_fmt"]) == ("h264", "yuv420p")
    assert (video["color_space"], video["r_frame_rate"]) == ("bt709", "25/1")
    assert (sound["codec_name"], sound["sample_rate"], sound["channels"]) == ("aac", "48000", 2)


def test_the_processor_takes_over_when_the_graphics_card_fails(
    tmp_path: Path, beeper: SourceVideo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(video_module, "gpu_encoding_works", lambda _: True)
    monkeypatch.setattr(video_module, "GPU_ENCODER", "h264_no_such_encoder")
    _, _, made = _render(tmp_path, _plan(end_ms=2_000), beeper)
    assert made.encoder == "libx264"
    assert "stopped in the middle" in made.notes[0]


def test_a_wrong_file_is_refused(
    tmp_path: Path, beeper: SourceVideo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If FFmpeg makes something else than planned, it must not look finished."""
    monkeypatch.setattr(TimeMap, "pictures", property(lambda _: 49))
    with pytest.raises(EngineError, match="it has 38 pictures and not 49"):
        _render(tmp_path, _plan(end_ms=2_000), beeper)


def test_a_video_that_ends_before_its_sound(tmp_path: Path) -> None:
    path = tmp_path / "short.mp4"
    ffmpeg(
        TOOLS,
        [
            *("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=3"),
            *("-f", "lavfi", "-i", "sine=duration=4", "-pix_fmt", "yuv420p", str(path)),
        ],
    )
    source = SourceVideo(path, 640, 360, Fraction(25), 0, 1, Colours())
    drawing, output, made = _render(tmp_path, _plan(start_ms=1_000, end_ms=4_000), source)
    assert made.pictures == 75 == drawing.time.pictures
    pictures = _pictures(output, SMALL)
    assert np.abs(pictures[-1].astype(int) - pictures[55]).mean() < 2


@pytest.mark.parametrize("name", ["old", "phone", "hdr"])
def test_colours_stay_right(tmp_path: Path, name: str) -> None:
    """The same red in videos that store colours differently."""
    path = tmp_path / "colours.mp4"
    encode = {
        "old": ("scale=out_color_matrix=bt601,format=yuv420p", "smpte170m", "bt709", "tv"),
        "phone": (
            "scale=out_color_matrix=bt709:out_range=pc,format=yuv420p",
            *("bt709", "bt709", "pc"),
        ),
        "hdr": (
            "zscale=t=linear:npl=203,format=gbrpf32le,"
            "zscale=p=bt2020:t=smpte2084:m=bt2020nc:r=tv:npl=203,format=yuv420p10le",
            *("bt2020nc", "smpte2084", "tv"),
        ),
    }
    filters, space, transfer, area = encode[name]
    marked = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr"
    ffmpeg(
        TOOLS,
        [
            *("-f", "lavfi", "-i", "color=0xC03020:size=640x360:rate=25:duration=2,format=gbrp"),
            *("-f", "lavfi", "-i", "sine=duration=2", "-vf", f"{marked},{filters}"),
            *("-colorspace", space, "-color_trc", transfer, "-color_range", area),
            *("-c:v", "libx264", "-crf", "10", str(path)),
        ],
    )
    colours = read_colours(TOOLS, path, 0, 360)
    assert (colours.hdr, colours.is_full_range) == ("pq" if name == "hdr" else None, area == "pc")
    source = SourceVideo(path, 640, 360, Fraction(25), 0, 1, colours)
    _, output, _ = _render(tmp_path, _plan(start_ms=0, end_ms=2_000), source)
    # Ask FFmpeg for the colours as a player would show them.
    seen = subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-i", str(output), "-frames:v", "1", "-vf"),
            *("scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-f", "rawvideo", "-"),
        ],
        capture_output=True,
        check=True,
    ).stdout
    red, green, blue = np.frombuffer(seen, np.uint8).reshape(480, 270, 3)[240, 135]
    allowed = 40 if name == "hdr" else 5  # Tone mapping changes the brightness on purpose.
    assert abs(int(red) - 0xC0) <= allowed
    assert abs(int(green) - 0x30) <= allowed
    assert abs(int(blue) - 0x20) <= allowed


# Pieces of the filter graph


def test_the_formula_goes_through_all_points() -> None:
    points = [(0.0, 5.0), (10.0, 5.0), (20.0, 30.0), (25.0, 10.0)]
    formula = _broken_line(points)
    calculate: Callable[[float], float] = lambda n: eval(  # noqa: S307, E731
        formula, {"clip": lambda v, a, b: min(max(v, a), b), "n": n}
    )
    for n, value in [(-3, 5), (5, 5), (15, 17.5), (20, 30), (22.5, 20), (99, 10)]:
        assert calculate(n) == pytest.approx(value, abs=0.01)
    assert _broken_line([(0.0, 7.0), (0.0, 7.0)]) == "7.000"


def test_the_fixed_area_holds_the_window() -> None:
    assert _even_span([100.7, 130.2], 607.5, 1920) == (100, 738)
    assert _even_span([1312.5], 607.5, 1920) == (1312, 1920)
    assert _even_span([0.0], 1080.0, 1080) == (0, 1080)


def test_branches_change_with_the_layout() -> None:
    plan = _plan(cuts=CUTS)
    time = TimeMap(plan, [c for c in CUTS if c.is_on], Fraction(25))
    branches = find_branches(plan, time)
    assert sum(branch.count for branch in branches) == time.pictures
    assert [branch.part.layout.value for branch in branches] == [
        *("single", "single", "fit", "split", "centre", "centre"),
    ]
    for branch in branches:
        assert branch.part.start_ms <= branch.first * 40
        assert (branch.first + branch.count) * 40 <= branch.part.end_ms


def test_colours_are_guessed_from_the_size() -> None:
    assert describe_colours({}, 1080) == Colours("bt709")
    assert describe_colours({}, 480) == Colours("bt601")
    assert describe_colours({"color_space": "bt470bg", "color_range": "pc"}, 1080) == Colours(
        "bt601", is_full_range=True
    )
    assert describe_colours({"color_transfer": "arib-std-b67"}, 2160) == Colours(
        "bt2020", hdr="hlg"
    )


def test_the_option_for_the_graph_exists() -> None:
    assert graph_option(TOOLS) in ("-filter_complex_script", "-/filter_complex")


# Sound


def test_joins_are_smooth_and_the_length_is_exact() -> None:
    clip = Span(start_ms=1_000, end_ms=9_000)
    cuts = [Span(start_ms=a, end_ms=a + 777) for a in (2_000, 4_000, 6_000)]
    time = TimeMap(clip, cuts, Fraction(30_000, 1001))
    steps = np.arange(10 * RATE) / RATE
    tone = np.repeat(np.sin(2 * np.pi * 220 * steps)[:, None], 2, axis=1).astype(np.float32)
    result = cut_sound(tone[RATE // 2 :], time, 500)
    assert len(result) == round(time.pictures * RATE * Fraction(1001, 30_000))
    # A click is a jump. The steepest place of the tone itself is 0.029.
    assert np.abs(np.diff(result[:, 0])).max() < 0.045
    # Outside of the joins, it is the original.
    second = time.pieces[1]
    place = round(second.place * RATE / time.rate) + JOIN_MS * RATE // 1000
    begin = round(second.first * RATE / time.rate) + JOIN_MS * RATE // 1000
    assert np.array_equal(result[place : place + 9_000], tone[begin : begin + 9_000])


def test_the_limiter_only_touches_peaks() -> None:
    steps = np.arange(RATE) / RATE
    quiet = np.repeat(0.3 * np.sin(2 * np.pi * 200 * steps)[:, None], 2, axis=1).astype(np.float32)
    assert limit(quiet) is quiet
    loud = quiet.copy()
    loud[20_000:20_400] *= 6
    limited = limit(loud)
    assert np.abs(limited).max() <= 0.8415
    assert np.array_equal(limited[:19_000], loud[:19_000])
    assert np.array_equal(limited[21_500:], loud[21_500:])


def test_silence_has_no_loudness(tmp_path: Path) -> None:
    assert measure_loudness(TOOLS, np.zeros((RATE, 2), np.float32), tmp_path) is None
