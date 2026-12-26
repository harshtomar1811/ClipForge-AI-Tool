"""Reads and converts real videos with FFmpeg."""

from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

import pytest

from clipforge.engines.errors import EngineError
from clipforge.engines.media import convert
from clipforge.engines.media.inspect import VideoFacts, inspect_video, is_variable
from clipforge.engines.media.tools import Tools
from media import make

Sample = Callable[[str], Path]
TOOLS = Tools()


@pytest.mark.parametrize("extension", [".mp4", ".mov", ".mkv", ".webm", ".avi", ".ts"])
def test_every_format_is_read_correctly(sample: Sample, extension: str) -> None:
    facts = inspect_video(TOOLS, sample(f"talk{extension}"))
    assert (facts.width, facts.height) == (640, 360)
    assert facts.duration_ms == pytest.approx(4000, abs=100)
    assert (facts.frame_rate, facts.variable_frame_rate) == (30, False)


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("empty.mp4", "empty_file"),
        ("text.mp4", "not_a_video"),
        ("playlist.mp4", "not_a_video"),
        ("silent.mp4", "no_sound"),
        ("sound_only.mp4", "no_picture"),
        ("cut.mp4", "damaged_file"),
        ("cut_without_index.mp4", "damaged_file"),
        ("short.mp4", "too_short"),
    ],
)
def test_unusable_files_are_refused_with_a_reason(sample: Sample, name: str, code: str) -> None:
    with pytest.raises(EngineError) as caught:
        inspect_video(TOOLS, sample(name))
    assert caught.value.code == code


def test_a_phone_video_is_measured_as_it_is_shown(sample: Sample, tmp_path: Path) -> None:
    """Phones film sideways and add a note that says: turn this when playing."""
    turned = tmp_path / "phone.mp4"
    make.ffmpeg("-display_rotation", "90", "-i", str(sample("talk.mp4")), "-c", "copy", str(turned))
    facts = inspect_video(TOOLS, turned)
    assert (facts.width, facts.height) == (360, 640)


@pytest.mark.parametrize("name", ["uneven.mp4", "uneven.webm"])
def test_an_uneven_frame_rate_is_noticed(sample: Sample, name: str) -> None:
    facts = inspect_video(TOOLS, sample(name))
    assert (facts.frame_rate, facts.variable_frame_rate) == (30, True)


def test_rounded_times_and_one_lost_frame_are_not_uneven() -> None:
    assert not is_variable([0.033, 0.033, 0.034] * 100)
    assert not is_variable([1 / 30] * 200 + [2 / 30])
    assert is_variable([1 / 30, 1 / 30, 2 / 30] * 100)


def _streams(facts: VideoFacts) -> dict[str, int]:
    return {"video_stream": facts.video_stream, "audio_stream": facts.audio_stream}


def _is_in_sync(video: Path, *, seconds: int, sound: Path | None = None) -> None:
    """Every flash and every beep must fall on a whole second."""
    expected = list(range(seconds))
    assert make.find_flashes(video, 30) == pytest.approx(expected, abs=0.07)
    assert make.find_beeps(sound or video) == pytest.approx(expected, abs=0.05)


@pytest.mark.parametrize("name", ["uneven.mp4", "uneven.webm"])
def test_the_steady_copy_is_even_and_in_sync(sample: Sample, tmp_path: Path, name: str) -> None:
    source, output = sample(name), tmp_path / "steady.mp4"
    before = inspect_video(TOOLS, source)
    progress: list[float] = []
    convert.make_steady_copy(
        TOOLS,
        source,
        output,
        **_streams(before),
        frame_rate=before.frame_rate,
        duration_ms=before.duration_ms,
        on_progress=progress.append,
    )
    after = inspect_video(TOOLS, output)
    assert (after.frame_rate, after.variable_frame_rate) == (Fraction(30), False)
    assert after.duration_ms == pytest.approx(before.duration_ms, abs=100)
    assert progress == sorted(progress)
    _is_in_sync(output, seconds=6)


@pytest.mark.parametrize("extension", [".mp4", ".mkv", ".avi", ".ts"])
def test_preview_and_sound_stay_in_sync(sample: Sample, tmp_path: Path, extension: str) -> None:
    source = sample(f"talk{extension}")
    preview, audio = tmp_path / "preview.mp4", tmp_path / "audio.wav"
    facts = inspect_video(TOOLS, source)
    convert.make_preview(
        TOOLS,
        source,
        preview,
        **_streams(facts),
        frame_rate=facts.frame_rate,
        duration_ms=facts.duration_ms,
        on_progress=lambda _: None,
    )
    convert.make_audio(
        TOOLS,
        source,
        audio,
        stream=facts.audio_stream,
        duration_ms=facts.duration_ms,
        on_progress=lambda _: None,
    )
    _is_in_sync(preview, seconds=4, sound=audio)
    _is_in_sync(preview, seconds=4)
    made = inspect_video(TOOLS, preview)
    assert (made.video_codec, made.audio_codec) == ("h264", "aac")
