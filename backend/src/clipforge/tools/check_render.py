"""Tests the finished videos on this computer: `.\\clipforge check-render`.

ClipForge makes films in which every flash, beep and word is known, cuts and captions
them like your clips, and then measures the finished files.
"""

import argparse
import shutil
import sys
import time as clock
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from clipforge.core.config import REPOSITORY_ROOT, Settings, get_settings
from clipforge.engines.edit.cuts import find_cuts
from clipforge.engines.edit.styles import BUILT_IN, CaptionStyle, FontName
from clipforge.engines.edit.timemap import TimeMap
from clipforge.engines.edit.types import Cut, CutKind, EditChoices, EditPlan, Headline, PlanWord
from clipforge.engines.errors import EngineError
from clipforge.engines.media.encoders import GPU_ENCODER, find_encoder_problem
from clipforge.engines.media.tools import Tools, ffmpeg
from clipforge.engines.render.types import (
    FULL_HD,
    ULTRA_HD,
    Colours,
    Quality,
    Rendered,
    Size,
    SourceVideo,
)
from clipforge.engines.render.video import Render
from clipforge.engines.speech.gpu import has_graphics_card
from clipforge.engines.speech.types import Filler, Language, Mark, MarkKind, TranscriptWord
from clipforge.engines.vision.types import Layout, Part, Point, Reason, Window
from clipforge.tools.check_ai import describe_computer
from clipforge.tools.measure_render import (
    cuts_inside_words,
    make_beeper,
    measure_captions,
    measure_sync,
    text_width,
)
from clipforge.tools.sample_stories import load_sample

FOLDER = "checks/render"
REPORT = REPOSITORY_ROOT / "reports" / "render-check.md"

RATE = Fraction(30)
SOURCE = Size(1920, 1080)
SECONDS = 105
MOST_APART_MS = 40
MOST_LATE_MS = 100

# What is said, and a headline.
_TEXTS = {
    Language.ENGLISH: (
        "Nobody told me that 412 people would come back",
        "The bread that sold out",
    ),
    Language.HINDI: (
        "शिक्षा का असली मूल्य विद्यार्थियों की मुश्किलें समझना है",
        "क्या ₹60 की किताब ज़िंदगी बदल सकती है?",
    ),
    Language.HINGLISH: (
        "Sabse badi galti hi sabse achha marketing hoti hai",
        "300 customers ne reply kiya",
    ),
}


@dataclass
class Report:
    rows: list[str] = field(default_factory=list)
    failed: bool = False

    def add(self, name: str, result: str, goal: str = "", passed: bool | None = None) -> None:
        state = "" if passed is None else "Passed" if passed else "Failed"
        self.failed |= passed is False
        self.rows.append(f"| {name} | {result} | {goal} | {state} |")
        print(f"  {'FAIL' if passed is False else ' OK ' if passed else 'INFO'}  {name}: {result}")

    def save(self, settings: Settings, folder: Path) -> None:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Render check",
            "",
            f"{datetime.now():%Y-%m-%d %H:%M}. {describe_computer(settings)}.",
            "",
            "Measured in finished files, with test films in which every moment is known.",
            "",
            "| Check | Result | Goal | |",
            "| --- | --- | --- | --- |",
            *self.rows,
            "",
            f"Pictures of all caption styles: `{folder / 'captions.jpg'}`",
        ]
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nThe report is in {REPORT}\nLook at the captions in {folder / 'captions.jpg'}")


@dataclass(frozen=True, slots=True)
class Check:
    settings: Settings
    tools: Tools
    folder: Path
    report: Report

    def render(
        self, plan: EditPlan, source: SourceVideo, name: str, size: Size, quality: Quality
    ) -> tuple[Path, Rendered, TimeMap]:
        work = self.empty_folder()
        output = self.folder / name
        drawing = Render(self.tools, plan, source, size, work)

        def show(fraction: float, message: str) -> None:
            print(f"\r  {fraction:>4.0%}  {message:<40}", end="", flush=True)

        made = drawing.write(output, quality, show)
        print(f"\r{'':<60}\r", end="", flush=True)
        return output, made, drawing.time

    def empty_folder(self) -> Path:
        work = self.folder / "work"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        return work


def _window(x: float, y: float, width: float, *, half: bool = False, to: float = -1) -> Window:
    height = width * 16 / 9 * (8 / 9 if half else 16 / 9)
    points = [Point(time_ms=0, x=x, y=y)]
    if to >= 0:
        points.append(Point(time_ms=30_000, x=to, y=y))
    return Window(width=width, height=min(1.0, height), points=points)


def the_plan(length_ms: int) -> EditPlan:
    """All layouts, thirteen cuts, captions and a headline. About 90 seconds stay."""
    full = 81 / 256
    parts = [
        Part(
            start_ms=0,
            end_ms=30_000,
            layout=Layout.SINGLE,
            reason=Reason.SPEAKER,
            windows=[_window(0.05, 0, full, to=0.6)],
        ),
        Part(start_ms=30_000, end_ms=60_000, layout=Layout.FIT, reason=Reason.SCREEN),
        Part(
            start_ms=60_000,
            end_ms=length_ms,
            layout=Layout.SPLIT,
            reason=Reason.BOTH_TALK,
            windows=[_window(0, 0.1, 0.45, half=True), _window(0.52, 0.1, 0.45, half=True)],
        ),
    ]
    lengths = (411, 1_500, 333, 1_900, 777, 1_234, 555, 1_100, 451, 1_999, 640, 390, 1_720)
    cuts = [
        Cut(
            start_ms=4_317 + 7_000 * i,
            end_ms=4_317 + 7_000 * i + length,
            kind=CutKind.SILENCE,
        )
        for i, length in enumerate(lengths)
    ]
    words = _words(_TEXTS[Language.ENGLISH][0].split() * 25, 1_500, length_ms)
    return EditPlan(
        start_ms=1_033,
        end_ms=length_ms - 300,
        width=SOURCE.width,
        height=SOURCE.height,
        parts=parts,
        cuts=cuts,
        words=[w for w in words if not any(c.overlap_ms(w.start_ms, w.end_ms) for c in cuts)],
        captions=BUILT_IN["bold"][1],
        headline=Headline(text=_TEXTS[Language.ENGLISH][1]),
    )


def _words(texts: Sequence[str], start_ms: int, end_ms: int) -> list[PlanWord]:
    return [
        PlanWord(start_ms=start_ms + 400 * i, end_ms=start_ms + 400 * i + 330, text=text)
        for i, text in enumerate(texts)
        if start_ms + 400 * (i + 1) < end_ms
    ]


def check_file(check: Check, plan: EditPlan, source: SourceVideo) -> None:
    """The main test: one long clip with everything, made twice."""
    report = check.report
    path, made, time = check.render(plan, source, "all.mp4", FULL_HD, Quality.FAST)
    apart = abs(made.duration_ms - time.length_ms)
    report.add(
        "Size and length",
        f"1080 x 1920, {made.pictures} pictures, {apart:.0f} ms from the plan",
        "exact, at most one picture",
        made.pictures == time.pictures and apart <= 1000 / RATE,
    )
    sync = measure_sync(check.tools, path, FULL_HD, time)
    worst = max((abs(value) for value in sync.apart), default=1e6)
    last = abs(sync.apart[-1]) if sync.apart else 1e6
    report.add(
        "Sound and picture",
        f"{last:.1f} ms apart at the end of {time.length_ms / 1000:.0f} s, at worst {worst:.1f} ms",
        f"below {MOST_APART_MS} ms",
        worst < MOST_APART_MS,
    )
    after = made.loudness_after or 0.0
    report.add("Loudness", f"{after:.1f} LUFS", "-14, at most 1 away", abs(after + 14) <= 1)
    report.add("Speed in Full HD", _speed(made, time))
    problem = find_encoder_problem(check.tools, GPU_ENCODER)
    if has_graphics_card():
        report.add(
            "Encoder of the graphics card",
            made.encoder if problem is None else problem,
            GPU_ENCODER,
            made.encoder == GPU_ENCODER,
        )
    for note in made.notes:
        report.add("Note", note)


def check_repeat_and_encoders(check: Check, plan: EditPlan, source: SourceVideo) -> None:
    short = plan.model_copy(update={"end_ms": 24_000})
    results = [
        check.render(short, source, f"again{i}.mp4", FULL_HD, quality)[1]
        for i, quality in enumerate((Quality.FAST, Quality.FAST, Quality.BEST))
    ]
    same = {(made.pictures, made.duration_ms) for made in results[:2]}
    check.report.add(
        "The same plan twice",
        "same number of pictures and same length" if len(same) == 1 else f"different: {same}",
        "the same",
        len(same) == 1,
    )
    check.report.add(
        "Best quality, on the processor",
        f"{results[2].encoder}, {results[2].pictures} pictures",
        "works, the same length",
        results[2].encoder == "libx264" and results[2].pictures == results[0].pictures,
    )


def check_ultra_hd(check: Check, plan: EditPlan, source: SourceVideo) -> None:
    short = plan.model_copy(update={"end_ms": 16_000})
    path, made, time = check.render(short, source, "ultra.mp4", ULTRA_HD, Quality.FAST)
    check.report.add(
        "4K",
        f"2160 x 3840, {made.pictures} pictures, {path.stat().st_size / 1e6:.0f} MB, "
        f"{made.encoder}",
        "exact",
        made.pictures == time.pictures,
    )
    check.report.add("Speed in 4K", _speed(made, time))


def _speed(made: Rendered, time: TimeMap) -> str:
    minute = made.seconds / time.length_ms * 60_000
    return f"{minute:.0f} s for a clip of one minute ({made.encoder})"


def check_words(check: Check) -> None:
    """Take silences and fillers out of three invented conversations."""
    wrong = cuts = 0
    for language in Language:
        story = load_sample(language).story
        words: list[TranscriptWord] = []
        marks: list[Mark] = []
        for number, sentence in enumerate(story.sentences):
            texts = sentence.text.split()
            step = (sentence.end_ms - sentence.start_ms) / len(texts)
            for index, text in enumerate(texts):
                begin = round(sentence.start_ms + index * step)
                # Some words are spoken as if they were an "um", with a little space around.
                is_filler = (number + index) % 17 == 3
                words.append(
                    TranscriptWord(
                        text="um" if is_filler else text,
                        start_ms=begin + (30 if is_filler else 0),
                        end_ms=round(begin + step) - (30 if is_filler else 0),
                        confidence=1,
                        filler=Filler.SOUND if is_filler else None,
                    )
                )
            if sentence.after_ms - sentence.end_ms >= 700:
                marks.append(
                    Mark(kind=MarkKind.SILENCE, start_ms=sentence.end_ms, end_ms=sentence.after_ms)
                )
        clip = Part(start_ms=0, end_ms=story.duration_ms, layout=Layout.FIT, reason=Reason.NO_FACE)
        for rate in (Fraction(24_000, 1001), Fraction(25), RATE, Fraction(60)):
            found = find_cuts(clip, words, marks, EditChoices())
            plan = EditPlan(
                start_ms=0,
                end_ms=story.duration_ms,
                width=1920,
                height=1080,
                parts=[clip],
                cuts=found,
                words=[
                    PlanWord(start_ms=w.start_ms, end_ms=w.end_ms, text=w.text)
                    for w in words
                    if w.filler is None
                ],
            )
            cuts += len(found)
            wrong += cuts_inside_words(plan, TimeMap(plan, found, rate))
    check.report.add(
        "Cuts inside of a word", f"{wrong} of {cuts} cuts", "0", wrong == 0 and cuts > 100
    )


def _dark_film(check: Check, seconds: int) -> SourceVideo:
    path = check.folder / "dark.mp4"
    ffmpeg(
        check.tools,
        [
            *("-f", "lavfi", "-i", f"color=black:size=1280x720:rate={RATE}:duration={seconds}"),
            *("-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={seconds}"),
            *("-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"),
            *("-c:a", "aac", "-shortest", str(path)),
        ],
    )
    return SourceVideo(path, 1280, 720, RATE, 0, 1, Colours())


def _dark_plan(texts: Sequence[str], seconds: int, style: CaptionStyle, headline: str) -> EditPlan:
    part = Part(
        start_ms=0,
        end_ms=seconds * 1000,
        layout=Layout.CENTRE,
        reason=Reason.MANUAL,
        windows=[_window(0.34, 0, 81 / 256)],
    )
    return EditPlan(
        start_ms=0,
        end_ms=seconds * 1000,
        width=1280,
        height=720,
        parts=[part],
        words=_words(texts, 300, seconds * 1000),
        captions=style,
        headline=Headline(text=headline) if headline else None,
    )


def check_captions(check: Check) -> None:
    seconds = 20
    film = _dark_film(check, seconds)
    late: list[float] = []
    for style in ("bold", "spotlight"):
        look = BUILT_IN[style][1].model_copy(update={"animated": False, "strong_colour": None})
        texts = [text for line, _ in _TEXTS.values() for text in line.split()] * 3
        plan = _dark_plan(texts, seconds, look, "")
        size = Size(540, 960)
        path, _, time = check.render(plan, film, f"captions-{style}.mp4", size, Quality.FAST)
        colour = look.highlight_colour
        bgr = tuple(int(colour[i : i + 2], 16) for i in (5, 3, 1))
        late += measure_captions(check.tools, path, size, plan, time, bgr)
    worst = max(late, key=abs)
    check.report.add(
        "Words light up in time",
        f"{len(late)} words, at worst {worst:+.0f} ms",
        f"at most {MOST_LATE_MS} ms",
        abs(worst) <= MOST_LATE_MS,
    )
    check_joined_letters(check, film)
    draw_samples(check, film, seconds)


def check_joined_letters(check: Check, film: SourceVideo) -> None:
    """In Hindi, k + sh become one letter. An invisible sign in between prevents that, so
    the joined one must be clearly narrower."""
    good = []
    for font in FontName:
        widths = []
        for text in ("\u0915\u094d\u0937" * 3, "\u0915\u094d\u200c\u0937" * 3):
            style = CaptionStyle(font=font, outline=0, highlight="none", animated=False)
            plan = _dark_plan([text], 2, style, "")
            picture = check.folder / "letters.png"
            Render(check.tools, plan, film, FULL_HD, check.empty_folder()).write_picture(
                picture, 400
            )
            image = cv2.imdecode(np.frombuffer(picture.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            widths.append(text_width(np.asarray(image, np.uint8)))
        good.append(0 < widths[0] < 0.92 * widths[1])
    check.report.add(
        "Hindi letters are joined",
        f"in {sum(good)} of {len(good)} fonts",
        "all fonts",
        all(good),
    )


def draw_samples(check: Check, film: SourceVideo, seconds: int) -> None:
    """All styles in all languages, for your own eyes."""
    rows = []
    for _, style in BUILT_IN.values():
        row = []
        for line, headline in _TEXTS.values():
            plan = _dark_plan(line.split(), seconds, style, headline)
            path = check.folder / "sample.jpg"
            drawing = Render(check.tools, plan, film, FULL_HD, check.empty_folder())
            drawing.write_picture(path, 1_200)
            image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            row.append(cv2.resize(np.asarray(image), (405, 720), interpolation=cv2.INTER_AREA))
            path.unlink()
        rows.append(np.concatenate(row, axis=1))
    done, data = cv2.imencode(".jpg", np.concatenate(rows))
    if done:
        (check.folder / "captions.jpg").write_bytes(data.tobytes())


def main() -> int:
    parser = argparse.ArgumentParser(prog=".\\clipforge check-render")
    parser.add_argument("--quick", action="store_true", help="a shorter film, and no 4K")
    options = parser.parse_args()
    settings, report = get_settings(), Report()
    settings.create_directories()
    folder = settings.data_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    check = Check(settings, Tools.from_settings(settings), folder, report)
    seconds = 36 if options.quick else SECONDS
    started = clock.monotonic()
    try:
        print("Making the test film")
        film = make_beeper(check.tools, folder / "film.mp4", seconds, size=SOURCE, rate=RATE)
        plan = the_plan(SECONDS * 1000).model_copy(update={"end_ms": seconds * 1000 - 300})
        check_file(check, plan, film)
        check_repeat_and_encoders(check, plan, film)
        if not options.quick:
            check_ultra_hd(check, plan, film)
        check_words(check)
        check_captions(check)
    except EngineError as error:
        print(f"\n  FAIL  {error.message}")
        return 1
    finally:
        shutil.rmtree(folder / "work", ignore_errors=True)
    print(f"  Finished in {clock.monotonic() - started:.0f} seconds")
    report.save(settings, folder)
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
