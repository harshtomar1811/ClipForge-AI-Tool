"""Tests the vertical frame on this computer: `.\\clipforge check-framing`.

ClipForge draws a short talk show with invented people. So it knows exactly where every
face is, who speaks when, and where the camera cuts. Then the real steps work on it, as
they do for your clips, and the result is compared with the truth.
"""

import argparse
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from clipforge.core.config import REPOSITORY_ROOT, Settings, get_settings
from clipforge.engines.errors import EngineError
from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.gpu import has_graphics_card
from clipforge.engines.vision.types import FramingFile, Layout, Part, Voice
from clipforge.jobs.stages.framing import FilmFacts, ShotsFile
from clipforge.storage.files import Storage
from clipforge.tools.check_ai import describe_computer
from clipforge.tools.drawn_people import (
    HEIGHT,
    WIDTH,
    DrawnFilm,
    Person,
    Take,
    draw_film,
    load_voices,
    place_of,
)
from clipforge.tools.running import run_stage

FOLDER = "checks/framing"
REPORT = REPOSITORY_ROOT / "reports" / "framing-check.md"
MOST_MEMORY_MB = 5632  # 5.5 GB

RATE = 25
CLOSE_ENOUGH = 2  # pictures


@dataclass
class Report:
    rows: list[str] = field(default_factory=list)
    failed: bool = False

    def add(self, name: str, result: str, goal: str = "", passed: bool | None = None) -> None:
        state = "" if passed is None else "Passed" if passed else "Failed"
        self.failed |= passed is False
        self.rows.append(f"| {name} | {result} | {goal} | {state} |")
        print(f"  {'FAIL' if passed is False else ' OK ' if passed else 'INFO'}  {name}: {result}")

    def save(self, settings: Settings, video: Path) -> None:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Framing check",
            "",
            f"{datetime.now():%Y-%m-%d %H:%M}. {describe_computer(settings)}.",
            "",
            "Measured with drawn people, so every answer is known. Real videos are harder.",
            "Check some parts in the app and run `.\\clipforge evaluate-framing` to measure those.",
            "",
            "| Check | Result | Goal | |",
            "| --- | --- | --- | --- |",
            *self.rows,
            "",
            f"What ClipForge saw and decided: `{video}`",
        ]
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nThe report is in {REPORT}\nThe video is in {video}")


def the_show() -> list[Take]:
    """49 seconds. The voices say the same short conversation twice."""
    left, right = Person(0, 330, 340, 170), Person(1, 950, 350, 170)
    return [
        # One person, who walks through the room while he speaks.
        Take(7, (Person(0, 350, 330, 220, walks_to=900),), camera=0),
        # Two people who take turns, and then one of them close.
        Take(12, (left, right), camera=1),
        Take(4.5, (Person(1, 640, 330, 260),), camera=2),
        # The same two from far away. Their faces have the height of one tenth.
        Take(14.5, (Person(0, 420, 380, 72), Person(1, 860, 385, 72)), camera=3),
        # A slide with the presenter in a corner.
        Take(5, (Person(0, 1130, 570, 150),), "slides"),
        # Somebody speaks who is not visible. The two others only listen.
        Take(6, (Person(0, 330, 340, 170), Person(2, 950, 350, 170)), camera=1),
    ]


def run(settings: Settings, folder: Path, only_cpu: bool) -> tuple[DrawnFilm, ShotsFile, Any]:
    """Draw the show, then do what the workers do."""
    tools = Tools.from_settings(settings)
    storage = Storage(settings.data_dir)
    print("Drawing the show")
    sound, turns, _ = load_voices(tools, folder, times=2)
    film = draw_film(tools, folder / "show.mp4", the_show(), sound, turns, rate=RATE)
    facts = FilmFacts(
        path=storage.relative(film.path), width=WIDTH, height=HEIGHT, rate_num=RATE, rate_den=1
    ).model_dump()

    def absolute(result: dict[str, Any]) -> str:
        return storage.absolute(result["path"]).read_text(encoding="utf-8")

    cuts = ShotsFile.model_validate_json(
        absolute(
            run_stage(
                "shots",
                {
                    "film": facts,
                    "duration_ms": film.length_ms,
                    "output": f"{FOLDER}/shots.json",
                },
            )
        )
    )
    voices = [
        Voice(start_ms=turn.start_ms, end_ms=turn.end_ms, speaker=turn.speaker) for turn in turns
    ]
    framing = {
        "start_ms": 0,
        "end_ms": film.length_ms,
        "preview": facts,
        # As if the video had Full HD, so that small faces may come closer.
        "source": {**facts, "width": 1920, "height": 1080},
        "sound": storage.relative(sound),
        "cuts": [cut.time_ms for cut in cuts.cuts],
        "voices": [voice.model_dump() for voice in voices],
        "output": f"{FOLDER}/framing.json",
    }
    made = FramingFile.model_validate_json(
        absolute(run_stage("framing", framing, only_cpu=only_cpu))
    )
    run_stage(
        "check_video",
        {
            "framing": f"{FOLDER}/framing.json",
            "preview": facts,
            "parts": [part.model_dump(mode="json") for part in made.parts],
            "names": [f"Person {number + 1}" for number in range(made.people)],
            "output": f"{FOLDER}/check.mp4",
        },
    )
    return film, cuts, made


def _part_at(made: FramingFile, time_ms: float) -> Part:
    return next(p for p in made.parts if time_ms < p.end_ms)


def _shows(part: Part, person: Person, x: float, y: float, time_ms: float) -> bool:
    """Is the whole face of this person visible?"""
    if part.layout == Layout.FIT:
        return True
    half, height = 0.37 * person.size, 0.5 * person.size
    for window in part.windows:
        left, top = window.at(time_ms)
        if (
            left * WIDTH <= x - half
            and x + half <= (left + window.width) * WIDTH
            and top * HEIGHT <= y - height
            and y + height <= (top + window.height) * HEIGHT
        ):
            return True
    return False


def compare(film: DrawnFilm, cuts: ShotsFile, made: FramingFile, report: Report) -> None:
    allowed = CLOSE_ENOUGH * 1000 // RATE
    found = [cut.time_ms for cut in cuts.cuts]
    right = [t for t in film.cut_times if any(abs(t - f) <= allowed for f in found)]
    wrong = [f for f in found if not any(abs(t - f) <= allowed for t in film.cut_times)]
    report.add(
        "Camera cuts",
        f"{len(right)} of {len(film.cuts)} found, {len(wrong)} wrong",
        "90% within 2 pictures, at most 10% wrong",
        len(right) >= 0.9 * len(film.cuts) and len(wrong) <= 0.1 * max(1, len(found)),
    )
    borders = {part.start_ms for part in made.parts}
    report.add(
        "No window moves across a cut",
        "yes" if set(found) <= borders else "no",
        "yes",
        set(found) <= borders,
    )

    alone, speaking = [], []
    begin = 0
    for take in film.takes:
        count = round(take.seconds * RATE)
        for step in range(count):
            number = begin + step
            # The middle of the time in which a picture is visible.
            time = number * 1000 / RATE
            part = _part_at(made, time + 0.5)
            places = {
                person.look: (person, *place_of(person, step / max(1, count - 1), number, RATE))
                for person in take.people
            }
            if take.kind == "camera" and len(places) == 1:
                ((person, x, y),) = places.values()
                alone.append(_shows(part, person, x, y, time))
            if take.kind == "camera" and len(places) == 2:
                for turn in film.turns:
                    if turn.start_ms <= time < turn.end_ms and turn.speaker in places:
                        speaking.append(_shows(part, *places[turn.speaker], time))
        begin += count
    share = sum(alone) / len(alone)
    report.add("One person: the whole face is visible", f"{share:.1%}", "98%", share >= 0.98)
    share = sum(speaking) / len(speaking)
    report.add("Two people: the speaker is visible", f"{share:.1%}", "85%", share >= 0.85)

    slide = _part_at(made, film.cut_times[3] + 2_500)
    report.add(
        "Slide with a presenter",
        slide.layout.value,
        "fit, nothing is cut off",
        slide.layout == Layout.FIT,
    )
    unclear = _part_at(made, film.cut_times[4] + 3_000)
    report.add(
        "A voice without a visible speaker",
        "marked for you" if unclear.is_uncertain else f"not marked, {unclear.layout.value}",
        "marked for you",
        unclear.is_uncertain,
    )
    short = [p for p in made.parts if p.length_ms < 1_000 and p.reason == "speaker"]
    report.add("Parts shorter than one second", str(len(short)), "0", not short)


def describe_run(made: FramingFile, report: Report) -> None:
    memory = (made.run.gpu_memory_mb or 0) / 1024
    has_card = has_graphics_card()
    report.add(
        "Who speaks",
        f"{made.run.device}, {memory:.1f} GB, {made.run.model}",
        "graphics card, below 5.5 GB" if has_card else "",
        (
            made.run.device == "Graphics card" and (made.run.gpu_memory_mb or 0) < MOST_MEMORY_MB
            if has_card
            else None
        ),
    )
    for note in made.run.notes:
        report.add("Note", note)
    seconds = made.run.seconds / (made.end_ms - made.start_ms) * 60_000
    report.add("Time for a clip of one minute", f"{math.ceil(seconds)} seconds")


def main() -> int:
    parser = argparse.ArgumentParser(prog=".\\clipforge check-framing")
    parser.add_argument("--cpu", action="store_true", help="do not use the graphics card")
    options = parser.parse_args()
    settings, report = get_settings(), Report()
    settings.create_directories()
    folder = settings.data_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    try:
        film, cuts, made = run(settings, folder, options.cpu)
    except EngineError as error:
        print(f"  FAIL  {error.message}")
        return 1
    compare(film, cuts, made, report)
    if not options.cpu:
        describe_run(made, report)
    report.save(settings, folder / "check.mp4")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
