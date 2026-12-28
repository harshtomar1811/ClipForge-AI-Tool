"""Rules for transcripts: saving, correcting, and measuring how good they are."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session, selectinload

from clipforge.core.errors import NotFoundError
from clipforge.db.models import (
    Project,
    Speaker,
    Transcript,
    TranscriptSegment,
    TranscriptWord,
)
from clipforge.engines.speech.assemble import find_fillers
from clipforge.engines.speech.text import WordErrors, align, count_errors
from clipforge.engines.speech.types import Language, TranscriptFile, Word


def save_transcript(session: Session, project: Project, made: TranscriptFile) -> Transcript:
    """Store a finished transcript as a new version. Older versions stay as they are."""
    newest = session.scalar(
        select(func.max(Transcript.version)).where(Transcript.project_id == project.id)
    )
    transcript = Transcript(
        id=uuid.uuid4(),
        project_id=project.id,
        version=(newest or 0) + 1,
        language=made.language,
        duration_ms=made.duration_ms,
        marks=[mark.model_dump(mode="json") for mark in made.marks],
        runs=[run.model_dump(mode="json") for run in made.runs],
    )
    speakers = [Speaker(id=uuid.uuid4(), position=index) for index in range(made.speakers)]
    transcript.speakers.extend(speakers)
    session.add(transcript)
    session.flush()

    # Thousands of rows in two statements. One by one, an hour of speech would keep
    # the database busy for seconds.
    segment_ids = [uuid.uuid4() for _ in made.segments]
    if made.segments:
        session.execute(
            insert(TranscriptSegment),
            [
                {
                    "id": segment_id,
                    "transcript_id": transcript.id,
                    "position": position,
                    "speaker_id": (
                        speakers[segment.speaker].id if segment.speaker is not None else None
                    ),
                    "start_ms": segment.start_ms,
                    "end_ms": segment.end_ms,
                    "text": segment.text,
                    "original_text": segment.text,
                    "confidence": segment.confidence,
                    "is_checked": False,
                }
                for position, (segment_id, segment) in enumerate(
                    zip(segment_ids, made.segments, strict=True)
                )
            ],
        )
        session.execute(
            insert(TranscriptWord),
            [
                {"segment_id": segment_id, "position": position, **word.model_dump()}
                for segment_id, segment in zip(segment_ids, made.segments, strict=True)
                for position, word in enumerate(segment.words)
            ],
        )
    return transcript


def get_transcript(
    session: Session, project_id: uuid.UUID, version: int | None = None
) -> Transcript:
    """One version of a project's transcript, by default the newest."""
    query = (
        select(Transcript)
        .where(Transcript.project_id == project_id)
        .options(
            selectinload(Transcript.speakers),
            selectinload(Transcript.segments).selectinload(TranscriptSegment.words),
        )
        .order_by(Transcript.version.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    if version is not None:
        query = query.where(Transcript.version == version)
    transcript = session.scalar(query)
    if transcript is None:
        raise NotFoundError("There is no transcript yet.", details={"project_id": str(project_id)})
    return transcript


def get_sentences(
    session: Session, project_id: uuid.UUID, start_ms: int, end_ms: int
) -> tuple[Transcript | None, Sequence[TranscriptSegment]]:
    """Only a part of the newest transcript. An hour has 9,000 words, and a clip has 200."""
    transcript = session.scalar(
        select(Transcript)
        .where(Transcript.project_id == project_id)
        .order_by(Transcript.version.desc())
        .limit(1)
    )
    if transcript is None:
        return None, []
    segments = session.scalars(
        select(TranscriptSegment)
        .where(
            TranscriptSegment.transcript_id == transcript.id,
            TranscriptSegment.end_ms > start_ms,
            TranscriptSegment.start_ms < end_ms,
        )
        .options(selectinload(TranscriptSegment.words))
        .order_by(TranscriptSegment.position)
        .execution_options(populate_existing=True)
    ).all()
    return transcript, segments


def list_versions(session: Session, project_id: uuid.UUID) -> Sequence[int]:
    return session.scalars(
        select(Transcript.version)
        .where(Transcript.project_id == project_id)
        .order_by(Transcript.version.desc())
    ).all()


def get_segment(session: Session, segment_id: uuid.UUID) -> TranscriptSegment:
    segment = session.get(TranscriptSegment, segment_id)
    if segment is None:
        raise NotFoundError("This sentence does not exist.")
    return segment


def correct_segment(session: Session, segment: TranscriptSegment, text: str) -> None:
    """Replace the text of a sentence, and find a time for every new word."""
    text = " ".join(text.split())
    segment.is_checked = True  # Whoever corrects a sentence has listened to it.
    if text == segment.text:
        return
    segment.text = text
    old = [
        Word(
            text=word.text,
            start_ms=word.start_ms,
            end_ms=word.end_ms,
            confidence=word.confidence or 0.0,
        )
        for word in segment.words
    ]
    typed = {index for index, word in enumerate(segment.words) if word.confidence is None}
    placed = place_words(old, text.split(), segment.start_ms, segment.end_ms)
    fillers = find_fillers([word for word, _ in placed], Language(segment.transcript.language))

    segment.words.clear()
    session.flush()  # The new words use the same positions as the old ones.
    segment.words.extend(
        TranscriptWord(
            position=position,
            text=word.text,
            start_ms=word.start_ms,
            end_ms=word.end_ms,
            confidence=None if source is None or source in typed else word.confidence,
            filler=filler,
        )
        for position, ((word, source), filler) in enumerate(zip(placed, fillers, strict=True))
    )


def place_words(
    old: Sequence[Word], new: Sequence[str], start_ms: int, end_ms: int
) -> list[tuple[Word, int | None]]:
    """Give every word of a corrected text a time.

    Unchanged words keep their exact time. The words in between share the time that
    is left, and longer words get more of it. The second value of each pair is the
    number of the old word that was kept.
    """
    kept = {
        pair.new: pair.old
        for pair in align([word.text for word in old], new)
        if pair.is_same and pair.new is not None and pair.old is not None
    }
    placed: list[tuple[Word, int | None]] = []
    index = 0
    while index < len(new):
        source = kept.get(index)
        if source is not None:
            placed.append((old[source].model_copy(update={"text": new[index]}), source))
            index += 1
            continue
        group = [index]
        while group[-1] + 1 < len(new) and group[-1] + 1 not in kept:
            group.append(group[-1] + 1)
        next_kept = kept.get(group[-1] + 1)
        begin = placed[-1][0].end_ms if placed else start_ms
        end = old[next_kept].start_ms if next_kept is not None else end_ms
        end = max(begin, end)
        lengths = [len(new[i]) for i in group]
        used = 0
        for i, length in zip(group, lengths, strict=True):
            first = begin + (end - begin) * used // sum(lengths)
            used += length
            last = begin + (end - begin) * used // sum(lengths)
            placed.append((Word(text=new[i], start_ms=first, end_ms=last, confidence=0.0), None))
        index = group[-1] + 1
    return placed


def measure_accuracy(transcript: Transcript) -> WordErrors:
    """Compare the model's text with yours, in the sentences you checked."""
    return sum(
        (
            count_errors(correct=segment.text, written=segment.original_text)
            for segment in transcript.segments
            if segment.is_checked
        ),
        WordErrors(),
    )
