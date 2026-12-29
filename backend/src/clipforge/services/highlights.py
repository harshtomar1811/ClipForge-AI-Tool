"""Rules for suggested clips: searching, saving, ranking, accepting and rejecting."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, ConflictError, NotFoundError
from clipforge.db.models import (
    AssetKind,
    CandidateStatus,
    Clip,
    ClipCandidate,
    HighlightRun,
    Job,
    JobQueue,
    JobStatus,
    MediaAsset,
    Project,
    Transcript,
    TranscriptSegment,
)
from clipforge.engines.errors import EngineError
from clipforge.engines.highlights.score import (
    Weights,
    choose,
    combine,
    load_weights,
    total_score,
)
from clipforge.engines.highlights.types import (
    Candidate,
    HighlightsFile,
    Sentence,
    Story,
    Wish,
)
from clipforge.engines.speech.assemble import ends_sentence
from clipforge.engines.speech.types import Language
from clipforge.schemas.media import AssetResult
from clipforge.services import jobs as job_service
from clipforge.services.transcripts import get_transcript
from clipforge.storage.files import Storage

STAGE = "highlights"

# A pause this long ends a thought, also without a full stop. Speech models for Hindi
# and Hinglish often write no full stops at all.
LONG_PAUSE_MS = 700

_STORY_FILE, _RESULT_FILE = "story.json", "highlights.json"


def current_weights() -> Weights:
    """The weights from the configuration file. A mistake in it is explained."""
    try:
        return load_weights()
    except EngineError as error:
        raise AppError(error.message) from error


def build_story(transcript: Transcript) -> Story:
    """The transcript as the search reads it, with all corrections."""
    segments = [segment for segment in transcript.segments if segment.words]
    speakers = {speaker.id: speaker.position for speaker in transcript.speakers}
    sentences = []
    for index, segment in enumerate(segments):
        before = segments[index - 1].words[-1].end_ms if index else 0
        after = (
            segments[index + 1].words[0].start_ms
            if index + 1 < len(segments)
            else transcript.duration_ms
        )
        start, end = segment.words[0].start_ms, segment.words[-1].end_ms
        # You wrote or checked these words, so they are certain.
        sure = [
            1.0 if w.confidence is None or segment.is_checked else w.confidence
            for w in segment.words
        ]
        sentences.append(
            Sentence(
                start_ms=start,
                end_ms=end,
                text=segment.text,
                speaker=speakers.get(segment.speaker_id) if segment.speaker_id else None,
                confidence=sum(sure) / len(sure),
                is_end=(
                    ends_sentence(segment.words[-1].text)
                    or after - end >= LONG_PAUSE_MS
                    or index + 1 == len(segments)
                ),
                before_ms=min(before, start),
                after_ms=max(after, end),
            )
        )
    return Story(
        language=Language(transcript.language),
        duration_ms=transcript.duration_ms,
        sentences=sentences,
    )


def request_highlights(
    session: Session, settings: Settings, project_id: uuid.UUID, wish: Wish
) -> Job:
    """Start a search. The result of the last search stays until the new one is saved."""
    job = create_search(session, settings, project_id, wish)
    session.commit()
    return job


def create_search(session: Session, settings: Settings, project_id: uuid.UUID, wish: Wish) -> Job:
    """Create the job of a search. The caller commits."""
    project = session.get(Project, project_id)
    if project is None:
        raise NotFoundError("This project does not exist.", details={"project_id": str(project_id)})
    # Locks the row on PostgreSQL. SQLite allows only one writer in any case.
    old = session.scalars(select(Job).where(Job.project_id == project_id, Job.stage == STAGE)).all()
    if any(job.status in (JobStatus.PENDING, JobStatus.PROCESSING) for job in old):
        raise ConflictError("ClipForge is already looking for clips. Wait, or cancel it first.")
    try:
        transcript = get_transcript(session, project_id)
    except NotFoundError as error:
        raise ConflictError("Clips are found in the transcript. Make it first.") from error
    story = build_story(transcript)
    if not story.sentences:
        raise ConflictError("This transcript has no text.")

    storage = Storage(settings.data_dir)
    # A copy of the text, so that corrections during the search change nothing.
    path = storage.work_path(project_id, _STORY_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(story.model_dump_json(), encoding="utf-8")
    sound = session.scalar(
        select(MediaAsset.path).where(
            MediaAsset.project_id == project_id, MediaAsset.kind == AssetKind.AUDIO
        )
    )
    # The same search again is a new wish: maybe Ollama was not running before.
    for job in old:
        session.delete(job)
    session.flush()
    params: dict[str, Any] = {
        "project_id": str(project_id),
        "transcript_id": str(transcript.id),
        "story": storage.relative(path),
        "sound": sound if sound and storage.exists(sound) else None,
        "output": storage.relative(storage.work_path(project_id, _RESULT_FILE)),
        "wish": wish.model_dump(),
        "weights": current_weights().model_dump(),
    }
    job, _ = job_service.create_job(
        session,
        stage=STAGE,
        # The language model needs the graphics card, like the speech models.
        queue=JobQueue.GPU,
        params=params,
        stage_key=job_service.make_stage_key(STAGE, params),
        max_attempts=settings.job_max_attempts,
        project_id=project_id,
    )
    return job


def save_highlights(
    session: Session, storage: Storage, job: Job, result: dict[str, Any]
) -> HighlightRun:
    """Store a finished search. Called by the worker, together with the end of the job."""
    path = storage.absolute(AssetResult.model_validate(result).path)
    made = HighlightsFile.model_validate_json(path.read_text(encoding="utf-8"))
    wish = Wish.model_validate(job.params["wish"])
    run = HighlightRun(
        id=uuid.uuid4(),
        project_id=job.project_id,
        transcript_id=uuid.UUID(job.params["transcript_id"]),
        **wish.model_dump(),
        prompt_version=made.prompt_version,
        summary=made.summary,
        possible=made.possible,
        report=made.run.model_dump(mode="json"),
    )
    run.candidates = [
        ClipCandidate(
            position=position,
            total=0.0,
            **candidate.model_dump(mode="json", exclude={"first", "last"}),
        )
        for position, candidate in enumerate(made.candidates)
    ]
    rank_candidates(run, Weights.model_validate(job.params["weights"]))
    session.add(run)
    session.flush()
    return run


def rank_candidates(run: HighlightRun, weights: Weights) -> None:
    """Calculate every score and the order again. Needs no model."""
    clips = [read_candidate(candidate) for candidate in run.candidates]
    for candidate, clip in zip(run.candidates, clips, strict=True):
        candidate.total = total_score(combine(clip.measured, clip.ratings), weights)
        candidate.rank = None
    for rank, index in enumerate(choose(clips, weights, run.wanted), start=1):
        run.candidates[index].rank = rank
    run.weights = weights.model_dump()


def read_candidate(row: ClipCandidate) -> Candidate:
    return Candidate(
        first=0,
        last=0,
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        text=row.text,
        reason=row.reason,
        measured=row.measured,
        ratings=row.ratings,
        headlines=row.headlines,
        twins=row.twins,
    )


def get_run(
    session: Session, project_id: uuid.UUID, run_id: uuid.UUID | None = None
) -> HighlightRun:
    """One search of a project, by default the newest."""
    query = (
        select(HighlightRun)
        .where(HighlightRun.project_id == project_id)
        .options(selectinload(HighlightRun.candidates), selectinload(HighlightRun.transcript))
        .order_by(HighlightRun.created_at.desc())
        .limit(1)
    )
    if run_id is not None:
        query = query.where(HighlightRun.id == run_id)
    run = session.scalar(query)
    if run is None:
        raise NotFoundError("There are no suggestions yet.")
    return run


def list_runs(session: Session, project_id: uuid.UUID) -> Sequence[HighlightRun]:
    return session.scalars(
        select(HighlightRun)
        .where(HighlightRun.project_id == project_id)
        .order_by(HighlightRun.created_at.desc())
    ).all()


def change_weights(session: Session, run_id: uuid.UUID, weights: Weights) -> HighlightRun:
    run = session.get(HighlightRun, run_id)
    if run is None:
        raise NotFoundError("This search does not exist.")
    rank_candidates(run, weights)
    session.commit()
    return run


def get_candidate(session: Session, candidate_id: uuid.UUID) -> ClipCandidate:
    candidate = session.get(ClipCandidate, candidate_id)
    if candidate is None:
        raise NotFoundError("This suggestion does not exist.")
    return candidate


def accept_candidate(session: Session, candidate_id: uuid.UUID, title: str) -> ClipCandidate:
    """Turn a suggestion into a clip. A second time only changes its title."""
    candidate = get_candidate(session, candidate_id)
    clip = _clip_of(session, candidate)
    if clip is None:
        clip = Clip(
            project_id=candidate.run.project_id,
            candidate_id=candidate.id,
            start_ms=candidate.start_ms,
            end_ms=candidate.end_ms,
        )
        session.add(clip)
    clip.title = title
    candidate.status = CandidateStatus.ACCEPTED
    session.commit()
    return candidate


def set_aside(
    session: Session, settings: Settings, candidate_id: uuid.UUID, status: CandidateStatus
) -> ClipCandidate:
    """Reject a suggestion, or undo a decision. An accepted clip is removed again."""
    candidate = get_candidate(session, candidate_id)
    removed: tuple[uuid.UUID, uuid.UUID] | None = None
    if (clip := _clip_of(session, candidate)) is not None:
        if any(render.path is not None for render in clip.renders):
            raise ConflictError(
                "This clip has finished exports. Delete them first, or keep the clip."
            )
        removed = clip.project_id, clip.id
        _delete_jobs(session, clip)
        session.delete(clip)
    candidate.status = status
    session.commit()
    if removed is not None:
        # First the rows, then the files, as for a whole project.
        Storage(settings.data_dir).remove_clip(*removed)
    return candidate


def _delete_jobs(session: Session, clip: Clip) -> None:
    """A worker that is busy with this clip notices that its job is gone, and stops."""
    for job in session.scalars(select(Job).where(Job.project_id == clip.project_id)):
        if job.params.get("clip_id") == str(clip.id):
            session.delete(job)


def _clip_of(session: Session, candidate: ClipCandidate) -> Clip | None:
    return session.scalar(select(Clip).where(Clip.candidate_id == candidate.id))


def list_clips(session: Session, project_id: uuid.UUID) -> Sequence[Clip]:
    return session.scalars(
        select(Clip).where(Clip.project_id == project_id).order_by(Clip.start_ms)
    ).all()


def star_sentences(
    session: Session, first: TranscriptSegment, through_id: uuid.UUID | None, *, is_starred: bool
) -> Sequence[TranscriptSegment]:
    """Mark a moment that you would publish, from one sentence to another."""
    last = session.get(TranscriptSegment, through_id) if through_id else first
    if last is None or last.transcript_id != first.transcript_id:
        raise NotFoundError("The second sentence does not belong to this transcript.")
    low, high = sorted((first.position, last.position))
    segments = session.scalars(
        select(TranscriptSegment)
        .where(
            TranscriptSegment.transcript_id == first.transcript_id,
            TranscriptSegment.position.between(low, high),
        )
        .order_by(TranscriptSegment.position)
    ).all()
    for segment in segments:
        segment.is_starred = is_starred
    session.commit()
    return segments
