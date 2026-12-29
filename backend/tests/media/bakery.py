"""A finished project for the tests of edits and exports: "bakery.mp4".

Twelve seconds in which every moment is known, a transcript, and two accepted clips.
"""

import uuid
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge.db.models import (
    CandidateStatus,
    Clip,
    ClipCandidate,
    ClipFraming,
    CropPart,
    HighlightRun,
    Project,
    Transcript,
)
from clipforge.engines.media.tools import Tools, ffmpeg
from clipforge.engines.render.types import Size
from clipforge.engines.speech.types import (
    Filler,
    Language,
    Mark,
    MarkKind,
    Segment,
    TranscriptFile,
    TranscriptWord,
)
from clipforge.services.transcripts import save_transcript
from clipforge.tools.measure_render import make_beeper

Work = Callable[[], int]
FIRST, SECOND = uuid.UUID(int=1), uuid.UUID(int=2)


def make_film(folder: Path) -> bytes:
    path = folder / "film.mp4"
    make_beeper(Tools(), path, 12, size=Size(640, 360), rate=Fraction(25))
    # A hum while somebody "speaks", and nearly nothing in between.
    speech = "+".join(f"between(t,{a},{b})" for a, b in ((0.6, 1.0), (3.05, 3.28), (3.4, 7.2)))
    spoken = path.with_name("spoken.mp4")
    ffmpeg(
        Tools(),
        [
            *("-i", str(path), "-f", "lavfi", "-i"),
            f"aevalsrc='0.2*sin(2*PI*200*t)*({speech})+0.0005*random(0)':s=48000:d=12",
            *("-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", str(spoken)),
        ],
    )
    return spoken.read_bytes()


def _transcript() -> TranscriptFile:
    """ "So" ... silence ... "um" "we lost 412 loaves" ... "basically" "in one day." """
    said: list[tuple[str, int, int, Filler | None]] = [
        ("So", 600, 1_000, None),
        ("um,", 3_000, 3_300, Filler.SOUND),
        ("we", 3_400, 3_700, None),
        ("lost", 3_700, 4_100, None),
        ("412", 4_100, 4_900, None),
        ("loaves", 4_900, 5_500, None),
        ("basically", 5_500, 6_100, Filler.WORD),
        ("in", 6_100, 6_300, None),
        ("one", 6_300, 6_600, None),
        ("day.", 6_600, 7_200, None),
    ]
    words = [
        TranscriptWord(text=t, start_ms=a, end_ms=b, filler=f, confidence=0.9)
        for t, a, b, f in said
    ]
    text = " ".join(word.text for word in words)
    segment = Segment(start_ms=600, end_ms=7_200, speaker=0, text=text, confidence=0.9, words=words)
    return TranscriptFile(
        language=Language.ENGLISH,
        duration_ms=12_000,
        speakers=1,
        segments=[segment],
        marks=[Mark(kind=MarkKind.SILENCE, start_ms=1_000, end_ms=3_000)],
        runs=[],
    )


def add_clips(session: Session, project_id: uuid.UUID) -> None:
    """A transcript, and two accepted clips with vertical frames."""
    save_transcript(session, session.get_one(Project, project_id), _transcript())
    session.flush()
    transcript = session.scalars(select(Transcript)).one()
    run = HighlightRun(
        project_id=project_id,
        transcript_id=transcript.id,
        min_ms=1,
        max_ms=2,
        wanted=2,
        possible=2,
    )
    session.add(run)
    session.flush()
    for position, (clip_id, start, end) in enumerate(
        ((FIRST, 500, 8_000), (SECOND, 8_000, 11_000))
    ):
        candidate = ClipCandidate(
            run_id=run.id,
            position=position,
            start_ms=start,
            end_ms=end,
            text="text",
            reason="reason",
            headlines=[{"text": "They lost all loaves", "source": "model"}],
            total=80,
            status=CandidateStatus.ACCEPTED,
        )
        session.add(candidate)
        session.flush()
        session.add(
            Clip(
                id=clip_id,
                project_id=project_id,
                candidate_id=candidate.id,
                title='Why: "412" loaves?',
                start_ms=start,
                end_ms=end,
            )
        )
        session.flush()
        add_frame(session, clip_id, start, end)


def add_frame(session: Session, clip_id: uuid.UUID, start: int, end: int) -> None:
    window = {"width": 0.3164, "height": 1.0, "points": [{"time_ms": 0, "x": 0.3, "y": 0.0}]}
    session.add(ClipFraming(clip_id=clip_id, path="x", width=640, height=360, people=1, report={}))
    session.add(
        CropPart(
            clip_id=clip_id,
            start_ms=start,
            end_ms=end,
            layout="single",
            people=[0],
            windows=[window],
            reason="speaker",
        )
    )
