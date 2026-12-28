"""Compares the suggestions with your own choice: `.\\clipforge evaluate-clips`.

Mark the moments you would publish with a star on the transcript page, before you look
at the suggestions. This command counts how many of the first ten suggestions match.
"""

import sys
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from clipforge.core.config import REPOSITORY_ROOT, get_settings
from clipforge.db.models import HighlightRun, Project, Transcript, TranscriptSegment
from clipforge.db.session import session_scope
from clipforge.engines.highlights.score import Weights, choose
from clipforge.engines.speech.types import Span
from clipforge.services.highlights import read_candidate
from clipforge.tools.measure import count_found, count_matches

REPORT = REPOSITORY_ROOT / "reports" / "clip-suggestions.md"

FIRST = 10
GOAL = 5
# With fewer moments, five matches among ten suggestions are hardly possible.
FEWEST_MOMENTS = 8


@dataclass(frozen=True, slots=True)
class Result:
    title: str
    language: str
    moments: int
    suggestions: int
    matches: int
    found: int
    # The same without the answers of the language model.
    measured_matches: int
    is_judged: bool


def starred_moments(transcript: Transcript) -> list[Span]:
    """Sentences with a star in a row form one moment."""
    moments: list[Span] = []
    previous = -2
    for segment in transcript.segments:
        if not segment.is_starred:
            continue
        if segment.position == previous + 1:
            moments[-1] = Span(start_ms=moments[-1].start_ms, end_ms=segment.end_ms)
        else:
            moments.append(Span(start_ms=segment.start_ms, end_ms=segment.end_ms))
        previous = segment.position
    return moments


def compare(run: HighlightRun, moments: list[Span], title: str) -> Result:
    weights = Weights.model_validate(run.weights)
    clips = [read_candidate(row) for row in run.candidates]
    plain = [clip.model_copy(update={"ratings": {}}) for clip in clips]
    best = [clips[i] for i in choose(clips, weights, FIRST)]
    measured = [plain[i] for i in choose(plain, weights, FIRST)]
    return Result(
        title=title,
        language=run.transcript.language,
        moments=len(moments),
        suggestions=len(best),
        matches=count_matches(best, moments),
        found=count_found(moments, best),
        measured_matches=count_matches(measured, moments),
        is_judged=run.prompt_version is not None,
    )


def collect() -> tuple[list[Result], list[str]]:
    """Every video with stars, and what is still missing for some of them."""
    results, missing = [], []
    with session_scope() as session:
        projects = session.scalars(
            select(Project)
            .where(Project.transcripts.any(Transcript.segments.any(TranscriptSegment.is_starred)))
            .order_by(Project.created_at)
        ).all()
        for project in projects:
            transcript = next(
                t for t in reversed(project.transcripts) if any(s.is_starred for s in t.segments)
            )
            run = next(
                (r for r in reversed(project.highlight_runs) if r.transcript_id == transcript.id),
                None,
            )
            if run is None:
                missing.append(f"{project.title}: search for clips first.")
                continue
            results.append(compare(run, starred_moments(transcript), project.title))
    return results, missing


def write_report(results: list[Result]) -> str:
    average = sum(result.matches for result in results) / len(results)
    measured = sum(result.measured_matches for result in results) / len(results)
    lines = [
        "# How well the suggestions match your choice",
        "",
        f"{datetime.now():%Y-%m-%d %H:%M}. Language model: {get_settings().language_model}.",
        "",
        "A suggestion matches if it shares at least half of the shorter one with a moment",
        "that you marked.",
        "",
        "| Video | Language | Your moments | Matches | Your moments found | Without the model |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        title = r.title.replace("|", "/")
        note = "" if r.is_judged else " (the model was not used)"
        lines.append(
            f"| {title} | {r.language} | {r.moments} | {r.matches} of {r.suggestions}{note} | "
            f"{r.found} of {r.moments} | {r.measured_matches} |"
        )
    state = "Passed" if average >= GOAL and len(results) >= 3 else "Not reached yet"
    lines += [
        "",
        f"Average: {average:.1f} matches, without the model {measured:.1f}. "
        f"Goal: {GOAL} of {FIRST}, in three videos. {state}.",
    ]
    if few := [r.title for r in results if r.moments < FEWEST_MOMENTS]:
        lines += [
            "",
            f"Fewer than {FEWEST_MOMENTS} moments are marked in: {', '.join(few)}. "
            "Then the goal can hardly be reached.",
        ]
    return "\n".join(lines) + "\n"


def main() -> int:
    results, missing = collect()
    for text in missing:
        print(f"  {text}")
    if not results:
        print("There is nothing to compare yet. Open a transcript, mark the moments you would")
        print("publish with a star, then search for clips, and run this command again.")
        return 1
    report = write_report(results)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")
    print(report)
    print(f"The report is in {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
