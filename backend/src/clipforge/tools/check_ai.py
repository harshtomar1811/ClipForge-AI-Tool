"""Tests the speech models on this computer: `.\\clipforge check-ai`.

Two Windows voices read a conversation. Windows also reports when each word begins,
so the correct words, times and speakers are all known. The result is a report with
measured numbers: word errors, word times, speakers, speed and graphics memory.
"""

import argparse
import json
import platform
import subprocess
import sys
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from clipforge.core.config import REPOSITORY_ROOT, Settings, get_settings
from clipforge.core.processes import ProgramNotFoundError, run_command
from clipforge.engines.errors import EngineError
from clipforge.engines.speech.models import SPEAKER_MODEL, ModelStore
from clipforge.engines.speech.types import RunReport, SpeakersFile, Turn, Word, WordsFile
from clipforge.tools.measure import compare_words, speaker_error_rate
from clipforge.tools.running import run_stage

FOLDER = "checks/ai"
REPORT = REPOSITORY_ROOT / "reports" / "ai-check.md"

MOST_GPU_MEMORY_MB = 5632  # 5.5 GB of the 6 GB
LONG_MINUTES = 60
BYTES_PER_MS = 32  # 16,000 samples a second with 2 bytes each


@dataclass(frozen=True, slots=True)
class Conversation:
    path: Path
    words: list[Word]
    turns: list[Turn]
    voices: list[str]
    length_ms: int


@dataclass(slots=True)
class Report:
    rows: list[tuple[str, str, str, bool | None]] = field(default_factory=list)

    def add(self, check: str, result: str, goal: str, passed: bool | None) -> None:
        self.rows.append((check, result, goal, passed))
        mark = {True: " OK ", False: "FAIL", None: "INFO"}[passed]
        print(f"  [{mark}] {check}: {result}" + (f" (goal: {goal})" if goal else ""), flush=True)


def join_lines(folder: Path) -> Conversation:
    """Join the spoken lines into one recording, and add up their times."""
    content = json.loads((folder / "lines.json").read_text(encoding="utf-8-sig"))
    sound = bytearray(500 * BYTES_PER_MS)
    words, turns = [], []
    for number, line in enumerate(content["lines"]):
        with wave.open(str(folder / line["file"]), "rb") as file:
            if (file.getframerate(), file.getnchannels(), file.getsampwidth()) != (16000, 1, 2):
                raise EngineError("wrong_sound_format", f"{line['file']} has the wrong format.")
            data = file.readframes(file.getnframes())
        offset = len(sound) // BYTES_PER_MS
        for word in line["words"]:
            start = offset + int(word["start_ms"])
            words.append(Word(text=word["text"], start_ms=start, end_ms=start, confidence=1))
        first, last = _loud_part(data)
        turns.append(Turn(speaker=line["speaker"], start_ms=offset + first, end_ms=offset + last))
        # Breaks of different lengths, as in a real conversation.
        sound += data + bytes((300 + number % 4 * 250) * BYTES_PER_MS)
    path = folder / "conversation.wav"
    _write(path, bytes(sound))
    return Conversation(path, words, turns, content["voices"], len(sound) // BYTES_PER_MS)


def _loud_part(data: bytes) -> tuple[int, int]:
    """Where a recording begins and ends to be louder than one percent."""
    samples = memoryview(data).cast("h")
    step = 160  # 10 milliseconds
    loud = [i for i in range(0, len(samples), step) if max(samples[i : i + step], default=0) > 330]
    return (loud[0] // 16, (loud[-1] + step) // 16) if loud else (0, 0)


def _write(path: Path, *parts: bytes) -> None:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        for part in parts:
            file.writeframes(part)


def make_long(conversation: Conversation, minutes: int) -> Path:
    """The same conversation again and again, until it is as long as a podcast."""
    with wave.open(str(conversation.path), "rb") as file:
        data = file.readframes(file.getnframes())
    path = conversation.path.with_name("long.wav")
    _write(path, *([data] * (minutes * 60_000 // conversation.length_ms + 1)))
    return path


def _describe_run(run: RunReport, length_ms: int) -> str:
    memory = f", {run.gpu_memory_mb / 1024:.1f} GB" if run.gpu_memory_mb is not None else ""
    speed = length_ms / 1000 / max(run.seconds, 0.1)
    return f"{run.device}, {run.seconds:.0f} s ({speed:.0f}x real time){memory}"


def _memory_is_fine(run: RunReport) -> bool | None:
    return None if run.gpu_memory_mb is None else run.gpu_memory_mb <= MOST_GPU_MEMORY_MB


class Checker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.report = Report()

    def _run(self, stage: str, sound: Path, *, only_cpu: bool = False, **params: Any) -> str:
        """Run a stage and return the text of the file it made."""
        relative = sound.relative_to(self.settings.data_dir).as_posix()
        output = f"{FOLDER}/{stage}.json"
        run_stage(stage, {"input": relative, "output": output, **params}, only_cpu=only_cpu)
        return (self.settings.data_dir / output).read_text(encoding="utf-8")

    def words(self, conversation: Conversation, *, only_cpu: bool = False) -> None:
        name = "Speech to text without the graphics card" if only_cpu else "Speech to text"
        models = {"en": self.settings.english_model}
        text = self._run(
            "transcribe", conversation.path, only_cpu=only_cpu, language="en", models=models
        )
        made = WordsFile.model_validate_json(text)
        errors, times = compare_words(conversation.words, made.words)
        run = _describe_run(made.run, conversation.length_ms)
        if only_cpu:
            self.report.add(name, run, "finishes", made.run.device == "Processor")
        else:
            on_card = made.run.device == "Graphics card"
            self.report.add(name, run, "graphics card, below 5.5 GB", on_card)
        self.report.add(f"{name}: model", made.run.model, "", None)
        for note in made.run.notes:
            self.report.add(f"{name}: note", note, "", None)
        rate = errors.rate or 0.0
        self.report.add(f"{name}: wrong words", f"{rate:.1%}", "10% or less", rate <= 0.10)
        self.report.add(
            f"{name}: word times within 0.1 seconds",
            f"{times.share_close:.0%} of {times.compared} words, typically "
            f"{times.typical_offset_ms:+.0f} ms, at worst {times.largest_offset_ms:+} ms",
            # The small model for the processor is only a replacement.
            "" if only_cpu else "90% or more",
            None if only_cpu else times.share_close >= 0.90,
        )

    def speakers(self, conversation: Conversation) -> None:
        text = self._run("speakers", conversation.path, speaker_count=None)
        made = SpeakersFile.model_validate_json(text)
        found = len({turn.speaker for turn in made.turns})
        self.report.add(
            "Telling speakers apart",
            _describe_run(made.run, conversation.length_ms),
            "graphics card, below 5.5 GB",
            made.run.device == "Graphics card",
        )
        if len(conversation.voices) < 2:
            self.report.add("Wrong speaker", "Windows has only one English voice", "", None)
            return
        rate = speaker_error_rate(conversation.turns, made.turns)
        result = f"{rate:.1%} of the time, {found} voices found"
        self.report.add("Wrong speaker", result, "15% or less", rate <= 0.15)

    def long_recording(self, conversation: Conversation, has_speakers: bool) -> None:
        path = make_long(conversation, LONG_MINUTES)
        length_ms = path.stat().st_size // BYTES_PER_MS
        models = {"en": self.settings.english_model}
        made = WordsFile.model_validate_json(
            self._run("transcribe", path, language="en", models=models)
        )
        runs = [("Speech to text", made.run)]
        if has_speakers:
            text = self._run("speakers", path, speaker_count=None)
            runs.append(("Telling speakers apart", SpeakersFile.model_validate_json(text).run))
        for name, run in runs:
            self.report.add(
                f"{LONG_MINUTES} minutes: {name}",
                _describe_run(run, length_ms),
                "finishes, below 5.5 GB",
                run.device == "Graphics card" and _memory_is_fine(run) is not False,
            )
        path.unlink()


def _attempt(report: Report, name: str, work: Callable[[], None]) -> None:
    """One failing check must not hide the others."""
    try:
        work()
    except EngineError as error:
        report.add(name, error.message, "", False)


def describe_computer(settings: Settings) -> str:
    try:
        fields = "--query-gpu=name,driver_version,memory.total"
        card = run_command(
            settings.nvidia_smi_path, [fields, "--format=csv,noheader"], timeout=10
        ).stdout
    except (ProgramNotFoundError, subprocess.SubprocessError, OSError):
        card = "no NVIDIA card"
    return f"{platform.system()} {platform.release()}, {card.strip() or 'no NVIDIA card'}"


def write_report(path: Path, rows: Sequence[tuple[str, str, str, bool | None]], about: str) -> None:
    marks = {True: "Passed", False: "Failed", None: ""}
    lines = [
        "# Speech check",
        "",
        f"{datetime.now():%Y-%m-%d %H:%M}. {about}.",
        "",
        "Measured with computer voices from Windows. They speak more clearly than people, so",
        "expect more wrong words in real videos. Correct a transcript in the app to measure that.",
        "",
        "| Check | Result | Goal | |",
        "| --- | --- | --- | --- |",
        *(f"| {check} | {result} | {goal} | {marks[ok]} |" for check, result, goal, ok in rows),
    ]
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(prog=".\\clipforge check-ai")
    parser.add_argument(
        "--quick", action="store_true", help=f"leave out the {LONG_MINUTES}-minute test"
    )
    options = parser.parse_args()
    settings = get_settings()
    settings.create_directories()
    checker = Checker(settings)
    conversation = join_lines(settings.data_dir / FOLDER)
    has_speakers = ModelStore(settings.model_dir).is_installed(SPEAKER_MODEL.name)
    print(f"\n{len(conversation.words)} words, {conversation.length_ms // 1000} seconds")

    _attempt(checker.report, "Speech to text", lambda: checker.words(conversation))
    if has_speakers:
        _attempt(checker.report, "Telling speakers apart", lambda: checker.speakers(conversation))
    else:
        checker.report.add(
            "Telling speakers apart", "Not installed. Run .\\clipforge models speakers", "", False
        )
    _attempt(
        checker.report,
        "Speech to text without the graphics card",
        lambda: checker.words(conversation, only_cpu=True),
    )
    if not options.quick:
        _attempt(
            checker.report,
            f"{LONG_MINUTES} minutes",
            lambda: checker.long_recording(conversation, has_speakers),
        )
    write_report(REPORT, checker.report.rows, describe_computer(settings))
    print(f"\nSaved in {REPORT}")
    return 1 if any(passed is False for *_, passed in checker.report.rows) else 0


if __name__ == "__main__":
    sys.exit(main())
