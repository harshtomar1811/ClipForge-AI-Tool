"""Measures the vertical frame on your own clips: `.\\clipforge evaluate-framing`.

Two things are measured. First, faces are searched again, now in every single picture,
to see whether the window cut any of them. Second, your own decisions are counted: a part
that you marked as right was right, and a part that you changed was wrong.
"""

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from clipforge.core.config import REPOSITORY_ROOT, Settings, get_settings
from clipforge.db.models import AssetKind, Clip, ClipFraming, CropPart, Project
from clipforge.db.session import session_scope
from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.types import Span
from clipforge.engines.vision.faces import YuNet
from clipforge.engines.vision.frames import Film, read_pictures
from clipforge.engines.vision.types import FramingFile, Layout, Part
from clipforge.services import framing as framing_service
from clipforge.storage.files import Storage

REPORT = REPOSITORY_ROOT / "reports" / "clip-framing.md"

FACE_GOAL, SPEAKER_GOAL = 0.98, 0.85
_LOOK_SIZE = 960


@dataclass(slots=True)
class Result:
    project: str
    title: str
    # Pictures with one face, and how many of them show it completely.
    pictures: int = 0
    complete: int = 0
    # Speaking time in parts that you looked at, and how much of it was right.
    checked_ms: int = 0
    right_ms: int = 0
    to_check: int = 0


def count_faces(tools: Tools, film: Film, parts: Sequence[Part], result: Result) -> None:
    """Search every picture of the parts that follow one person."""
    finder = YuNet()
    for part in parts:
        if part.layout != Layout.SINGLE or len(part.people) != 1:
            continue
        window = part.windows[0]
        first = film.first_at(part.start_ms)
        pictures = read_pictures(
            tools,
            film,
            size=film.fit(_LOOK_SIZE),
            start_ms=part.start_ms,
            end_ms=part.end_ms,
        )
        for number, picture in enumerate(pictures, start=first):
            faces = finder.find(picture)
            left, top = window.at(float(number * 1000 / film.rate))
            # Only the face that this window follows: the one nearest to its middle.
            near = [
                face
                for face in faces
                if left - window.width / 2 < face.x + face.width / 2 < left + 1.5 * window.width
            ]
            if not near:
                continue
            face = min(near, key=lambda f: abs(f.x + f.width / 2 - left - window.width / 2))
            result.pictures += 1
            tiny = 0.004
            result.complete += (
                face.x >= left - tiny
                and face.x + face.width <= left + window.width + tiny
                and face.y >= top - tiny
                and face.y + face.height <= top + window.height + tiny
            )


def count_decisions(
    made: FramingFile, rows: Sequence[CropPart], speech: Sequence[Span], result: Result
) -> None:
    for row in rows:
        if not row.is_checked:
            result.to_check += 1
            continue
        for part in made.parts:
            start, end = max(row.start_ms, part.start_ms), min(row.end_ms, part.end_ms)
            if start >= end:
                continue
            spoken = sum(span.overlap_ms(start, end) for span in speech)
            result.checked_ms += spoken
            is_same = (part.layout, sorted(part.people)) == (row.layout, sorted(row.people))
            if is_same or not row.is_manual:
                result.right_ms += spoken


def collect(settings: Settings) -> list[Result]:
    tools, storage = Tools.from_settings(settings), Storage(settings.data_dir)
    results = []
    with session_scope() as session:
        rows = session.execute(
            select(Clip, ClipFraming, Project)
            .join(ClipFraming, ClipFraming.clip_id == Clip.id)
            .join(Project, Project.id == Clip.project_id)
            .order_by(Project.created_at, Clip.start_ms)
        ).all()
        for clip, framing, project in rows:
            if not storage.exists(framing.path):
                continue
            preview = next((a for a in project.assets if a.kind == AssetKind.PREVIEW), None)
            if preview is None or not storage.exists(preview.path):
                continue
            made = framing_service.read_file(storage, framing)
            facts = framing_service.film_facts(preview)
            film = Film(storage.absolute(facts.path), facts.width, facts.height, facts.rate)
            print(f"  {project.title}: {clip.title}")
            result = Result(project.title, clip.title)
            count_faces(tools, film, made.parts, result)
            _, voices = framing_service.voices_in(session, clip)
            count_decisions(made, clip.crop_parts, voices, result)
            results.append(result)
    return results


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else ""


def write_report(results: Sequence[Result]) -> str:
    pictures = sum(r.pictures for r in results)
    complete = sum(r.complete for r in results)
    checked = sum(r.checked_ms for r in results)
    right = sum(r.right_ms for r in results)
    lines = [
        "# How well the vertical frames fit",
        "",
        f"{datetime.now():%Y-%m-%d %H:%M}",
        "",
        "| Video | Clip | Whole face visible | Right person, by your check | Not checked yet |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        names = " | ".join(text.replace("|", "/") for text in (r.project, r.title))
        lines.append(
            f"| {names} | {_share(r.complete, r.pictures)} | {_share(r.right_ms, r.checked_ms)} "
            f"| {r.to_check} parts |"
        )
    lines.append("")
    if pictures:
        state = "Passed" if complete / pictures >= FACE_GOAL else "Not reached yet"
        lines.append(
            f"Whole face visible: {complete / pictures:.1%} of {pictures:,} pictures. "
            f"Goal: {FACE_GOAL:.0%}. {state}."
        )
    if checked:
        state = "Passed" if right / checked >= SPEAKER_GOAL else "Not reached yet"
        lines.append(
            f"Right person: {right / checked:.1%} of {checked / 1000:.0f} seconds of speech that "
            f"you checked. Goal: {SPEAKER_GOAL:.0%}. {state}."
        )
    else:
        lines.append(
            "You have not checked any part yet. Open a clip with Vertical frame, and mark each "
            "part as right or change it."
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    results = collect(get_settings())
    if not results:
        print("There is nothing to measure yet. Accept a clip on the page Generated clips and")
        print("frame it, then run this command again.")
        return 1
    report = write_report(results)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")
    print(f"\n{report}\nThe report is in {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
