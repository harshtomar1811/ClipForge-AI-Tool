"""Cuts, faces, sound and screens, with pictures that are drawn here."""

import hashlib
import subprocess
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import pytest

from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.gpu import Attempt
from clipforge.engines.vision.check_video import make_vertical, part_at
from clipforge.engines.vision.faces import WEIGHTS, YuNet
from clipforge.engines.vision.frames import Film, Picture, read_pictures, write_pictures
from clipforge.engines.vision.path import stay_at
from clipforge.engines.vision.screens import looks_like_screen
from clipforge.engines.vision.shots import find_cuts, refine_cut, time_of
from clipforge.engines.vision.talking import LrAsd, cut_out_faces, describe_sound
from clipforge.engines.vision.tracks import Track
from clipforge.engines.vision.types import Layout, Part, Reason
from clipforge.tools.drawn_people import Person, _corner_camera, _room, _slide, draw_person

TOOLS = Tools()
SIZE = (320, 180)


def _film(path: Path, scenes: list[str], rate: str) -> Film:
    """Each scene is a filter of FFmpeg that makes a moving picture."""
    inputs = [part for scene in scenes for part in ("-f", "lavfi", "-i", scene)]
    joined = "".join(f"[{i}:v]" for i in range(len(scenes)))
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-y", *inputs),
            *("-filter_complex", f"{joined}concat=n={len(scenes)}:v=1[v]", "-map", "[v]"),
            *("-r", rate, "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", str(path)),
        ],
        check=True,
    )
    return Film(path, *SIZE, Fraction(rate))


def _scene(kind: str, pictures: int, rate: str, more: str = "") -> str:
    return (
        f"{kind}=size=320x180:rate={rate},trim=end_frame={pictures},setpts=PTS-STARTPTS"
        f"{more},format=yuv420p,setsar=1"
    )


@pytest.mark.parametrize("rate", ["25", "30000/1001", "24"])
def test_cuts_are_found_to_the_picture(tmp_path: Path, rate: str) -> None:
    flash = ",eq=brightness='if(between(n,20,21),0.8,0)':eval=frame"
    # A slow pan, which changes the whole picture but is no cut.
    pan = ",crop=160:90:x='n':y=20,scale=320:180"
    film = _film(
        tmp_path / "cuts.mp4",
        [
            _scene("testsrc2", 40, rate),
            _scene("mandelbrot", 50, rate, flash),
            _scene("smptebars", 30, rate),
            _scene("testsrc2", 60, rate, pan),
            _scene("mandelbrot", 35, rate),
        ],
        rate,
    )
    cuts = find_cuts(TOOLS, film, end_ms=time_of(215, film.rate))
    assert [cut.time_ms for cut in cuts] == [time_of(n, film.rate) for n in (40, 90, 120, 180)]
    assert all(cut.score > 14 for cut in cuts)
    # Only a part of the video. Times still count from its beginning.
    inside = find_cuts(TOOLS, film, start_ms=1_800, end_ms=4_600)
    assert [cut.time_ms for cut in inside] == [
        time for n in (90, 120) if 1_800 < (time := time_of(n, film.rate)) < 4_600
    ]


def test_a_cut_in_a_faster_video_is_found_exactly(tmp_path: Path) -> None:
    """The preview has 30 pictures a second, this video 60. Picture 61 is between two."""
    film = _film(
        tmp_path / "fast.mp4", [_scene("testsrc2", 61, "60"), _scene("mandelbrot", 60, "60")], "60"
    )
    exact = time_of(61, film.rate)
    for found in (1_000, 1_033):
        assert refine_cut(TOOLS, film, found) == exact


def test_times_are_rounded_down() -> None:
    rate = Fraction(30000, 1001)
    assert [time_of(n, rate) for n in (0, 1, 2, 3)] == [0, 33, 66, 100]


def test_a_missing_video_is_explained(tmp_path: Path) -> None:
    film = Film(tmp_path / "nothing.mp4", *SIZE, Fraction(25))
    with pytest.raises(EngineError, match="could not be read"):
        list(read_pictures(TOOLS, film, size=SIZE))


def test_stopping_early_ends_ffmpeg(tmp_path: Path) -> None:
    film = _film(tmp_path / "long.mp4", [_scene("testsrc2", 500, "25")], "25")
    pictures = read_pictures(TOOLS, film, size=SIZE, start_ms=1_000)
    first = next(pictures)
    assert first.shape == (180, 320, 3)
    pictures.close()


def _portrait(size: float, mouth: float = 0.0) -> Picture:
    picture = _room(0).copy()
    draw_person(picture, 0, 640, 300, size, mouth, blinks=False)
    return picture


@pytest.mark.parametrize("size", [40, 90, 200, 330])
def test_faces_of_every_size(size: int) -> None:
    (face,) = YuNet().find(_portrait(size))
    assert face.x + face.width / 2 == pytest.approx(0.5, abs=0.01)
    assert face.height * 720 == pytest.approx(size, rel=0.2)
    assert face.y < face.eyes < face.y + face.height / 2
    assert YuNet().find(_room(0)) == []


def test_a_video_that_cannot_be_written_is_explained(tmp_path: Path) -> None:
    sound = tmp_path / "sound.wav"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc", "-t", "1", str(sound)],
        check=True,
    )
    picture = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    output = tmp_path / "no such folder" / "out.mp4"
    with (
        pytest.raises(EngineError, match="could not be written"),
        write_pictures(TOOLS, output, size=SIZE, rate=Fraction(25), sound=sound) as add,
    ):
        for _ in range(200):
            add(picture)


def test_the_model_files_are_the_right_ones() -> None:
    """The licences belong to exactly these files. See weights/README.md."""
    readme = (WEIGHTS / "README.md").read_text(encoding="utf-8")
    for path in WEIGHTS.iterdir():
        if path.suffix in (".onnx", ".safetensors"):
            assert hashlib.sha256(path.read_bytes()).hexdigest() in readme, path.name


def test_the_sound_table_is_the_one_the_model_knows() -> None:
    """Made once with python_speech_features 0.6, for this tone."""
    time = np.arange(16_000) / 16_000
    tone = (0.3 * np.sin(2 * np.pi * 440 * time) * (1 + np.sin(6 * time))).astype(np.float32)
    table = describe_sound(tone, 20)
    assert table.shape == (80, 13)
    expected = [
        [
            19.62,
            18.90,
            1.84,
            -14.04,
            -27.04,
            -33.38,
            -29.54,
            -18.44,
            -3.18,
            10.10,
            18.04,
            17.96,
            11.89,
        ],
        [
            20.44,
            19.51,
            2.64,
            -13.19,
            -26.17,
            -32.53,
            -28.69,
            -17.67,
            -2.37,
            10.80,
            18.88,
            18.68,
            12.38,
        ],
    ]
    assert np.abs(table[[0, 40]] - np.array(expected)).max() < 0.02


REFERENCE = [
    [
        19.619,
        18.902,
        1.842,
        -14.039,
        -27.038,
        -33.378,
        -29.537,
        -18.443,
        -3.182,
        10.097,
        18.039,
        17.956,
        11.89,
    ],
    [
        20.441,
        19.508,
        2.644,
        -13.189,
        -26.171,
        -32.527,
        -28.686,
        -17.674,
        -2.367,
        10.798,
        18.884,
        18.682,
        12.377,
    ],
]


def test_a_silent_face_does_not_talk() -> None:
    """The mouth moves, but there is no sound. That is chewing."""
    rows = np.tile([0.45, 0.3, 0.1, 0.22, 0.4], (50, 1))
    track = Track(0, 0, rows, 1.0)
    pictures = [_portrait(200, mouth=0.5 + 0.5 * np.sin(n)) for n in range(50)]
    (film,) = cut_out_faces(pictures, [track])
    assert film.shape == (50, 112, 112)
    model = LrAsd(Attempt("cpu", 4))
    assert model.judge(film, describe_sound(np.zeros(40_000, np.float32), 50)).max() < 0.2


def test_pieces_of_different_batches_give_the_same_answer() -> None:
    random = np.random.default_rng(1)
    faces = random.integers(0, 255, (160, 112, 112), np.uint8)
    table = random.normal(0, 5, (640, 13)).astype(np.float32)
    one, four = (LrAsd(Attempt("cpu", size)).judge(faces, table) for size in (1, 4))
    assert len(one) == 160
    assert np.abs(one - four).max() < 0.001


def test_screens_are_recognised() -> None:
    presenter = Person(0, 1130, 570, 150)
    slide = _slide()
    _corner_camera(slide, presenter, 1130, 570, 0.3, False)
    corner = Track(0, 0, np.tile([0.84, 0.68, 0.09, 0.2, 0.76], (10, 1)), 1.0)
    assert looks_like_screen([slide], [corner])
    assert not looks_like_screen([slide], [])
    assert not looks_like_screen([_portrait(150)], [corner])
    # A black stage is one colour as well, but there is nothing to read.
    stage = np.full((720, 1280, 3), 16, np.uint8)
    draw_person(stage, 0, 1130, 570, 100, 0, blinks=False)
    assert not looks_like_screen([stage], [corner])


@pytest.mark.parametrize("layout", list(Layout))
def test_every_layout_gives_a_vertical_picture(layout: Layout) -> None:
    aspect = 16 / 9
    windows = {Layout.FIT: 0, Layout.SPLIT: 2}.get(layout, 1)
    part = Part(
        start_ms=0,
        end_ms=1_000,
        layout=layout,
        windows=[stay_at(0.5, 0.5, aspect, 0)] * windows,
        reason=Reason.MANUAL,
    )
    picture = make_vertical(_portrait(200), part, 0, (270, 480))
    assert picture.shape == (480, 270, 3)
    if layout == Layout.FIT:
        # The whole width is there: the lamp on the left too.
        small = cv2.resize(_portrait(200), (270, 152), interpolation=cv2.INTER_AREA)
        assert np.abs(picture[164:316].astype(int) - small).mean() < 1


def test_the_part_of_a_moment() -> None:
    parts = [
        Part(start_ms=a, end_ms=b, layout=Layout.FIT, reason=Reason.NO_FACE)
        for a, b in ((0, 1_001), (1_001, 2_000))
    ]
    # The picture at 1001.0 belongs to the new part, also when it is stored as 1000.999.
    assert part_at(parts, 1_000.999) is parts[1]
    assert part_at(parts, 966.7) is parts[0]
    assert part_at(parts, 5_000) is parts[1]
