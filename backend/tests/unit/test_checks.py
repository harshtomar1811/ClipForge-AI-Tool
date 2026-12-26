from collections.abc import Sequence

import pytest

from clipforge.core.config import Settings
from clipforge.core.processes import CommandResult, ProgramNotFoundError
from clipforge.engines.media import encoders
from clipforge.schemas.system import CheckStatus, SystemCheck
from clipforge.system import checks


def _facts(check: SystemCheck) -> dict[str, str]:
    return {fact.label: fact.value for fact in check.facts}


def _answer(monkeypatch: pytest.MonkeyPatch, result: CommandResult) -> None:
    monkeypatch.setattr(checks, "run_command", lambda *_, **__: result)


def test_the_gpu_report_is_read(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    line = "NVIDIA GeForce RTX 4050 Laptop GPU, 580.97, 6141, 912, 47\n"
    _answer(monkeypatch, CommandResult(0, line, ""))
    check = checks.check_gpu(settings)
    assert check.status == CheckStatus.OK
    assert check.summary == "NVIDIA GeForce RTX 4050 Laptop GPU"
    assert _facts(check) == {
        "GPU memory": "6.0 GB",
        "In use": "0.9 GB",
        "Temperature": "47 °C",
        "Driver": "580.97",
    }


@pytest.mark.parametrize("output", ["", "No devices were found", "a, b"])
def test_strange_gpu_answers_become_a_warning(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, output: str
) -> None:
    _answer(monkeypatch, CommandResult(0, output, ""))
    assert checks.check_gpu(settings).status == CheckStatus.WARNING


def test_missing_ffmpeg_is_an_error_with_a_fix(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*_: object, **__: object) -> CommandResult:
        raise ProgramNotFoundError("ffmpeg")

    monkeypatch.setattr(checks, "run_command", missing)
    check = checks.check_ffmpeg(settings)
    assert check.status == CheckStatus.ERROR
    assert "winget install Gyan.FFmpeg" in check.fix


@pytest.mark.parametrize(
    ("working", "status", "gpu_result"),
    [
        ({"h264_nvenc", "libx264"}, CheckStatus.OK, "Passed"),
        ({"libx264"}, CheckStatus.WARNING, "Failed: Cannot load nvcuda.dll"),
        (set(), CheckStatus.ERROR, "Failed: Cannot load nvcuda.dll"),
    ],
)
def test_encoder_results_decide_the_status(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    working: set[str],
    status: CheckStatus,
    gpu_result: str,
) -> None:
    def fake(_: str, arguments: Sequence[str], **__: object) -> CommandResult:
        if arguments == ["-version"]:
            return CommandResult(0, "ffmpeg version 8.0-full_build Copyright", "")
        if working & set(arguments):
            return CommandResult(0, "", "")
        return CommandResult(1, "", "[h264_nvenc @ 0x5624] Cannot load nvcuda.dll\nmore text")

    monkeypatch.setattr(checks, "run_command", fake)
    monkeypatch.setattr(encoders, "run_command", fake)
    encoders.forget_encoder_tests()
    check = checks.check_ffmpeg(settings)
    assert check.status == status
    assert _facts(check)["GPU encoder test"] == gpu_result
    assert _facts(check)["FFmpeg version"] == "8.0-full_build"


def test_one_broken_check_does_not_hide_the_others(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, database: None
) -> None:
    def check_broken(_: Settings) -> SystemCheck:
        raise RuntimeError("boom")

    monkeypatch.setattr(checks, "CHECKS", (check_broken, checks.check_database))
    report = checks.build_report(settings)
    assert [check.status for check in report.checks] == [CheckStatus.ERROR, CheckStatus.OK]
    assert report.status == CheckStatus.ERROR
