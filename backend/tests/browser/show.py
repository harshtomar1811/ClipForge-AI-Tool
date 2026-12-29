"""The prepared video of the browser tests, and a copy of it for every single test."""

import shutil
import time
import uuid
from pathlib import Path
from typing import Any, TypeVar

from fastapi import APIRouter
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db.base import Base
from clipforge.db.models import (
    CandidateStatus,
    Clip,
    ClipCandidate,
    HighlightRun,
    Job,
    JobStatus,
    MediaAsset,
    Project,
    Render,
    Shot,
    Transcript,
)
from clipforge.db.session import get_session_factory, session_scope
from clipforge.engines.highlights.score import Weights
from clipforge.engines.highlights.types import Criterion
from clipforge.engines.media.inspect import inspect_video
from clipforge.engines.media.tools import Tools
from clipforge.engines.speech.types import Language, Segment, TranscriptFile, TranscriptWord
from clipforge.jobs import dispatch
from clipforge.services import editing, framing, projects
from clipforge.services.transcripts import save_transcript
from clipforge.storage.files import Storage
from clipforge.tools import drawn_people
from clipforge.tools.sample_stories import FOLDER as SAMPLES
from media import make
from social.studio import make_clip

LENGTH_MS = 24_000
CLIP = (1_600, 17_600)
TITLE = "What can a normal laptop really do?"
HEADLINES = [TITLE, "Artificial intelligence on a normal laptop", "क्या एक लैपटॉप काफी है?"]
# What the two voices really say, sentence by sentence, and by whom.
SAID = [
    (0, 1_724, 3_000, "Welcome to the show."),
    (0, 3_100, 6_545, "Today we talk about artificial intelligence on a normal laptop."),
    (1, 7_520, 8_700, "That sounds great."),
    (1, 8_800, 12_675, "I have a small graphics card, and I want to use it well."),
    (0, 13_972, 16_000, "Then let us begin with the first question."),
    (0, 16_100, 17_455, "What can it really do?"),
    (1, 20_323, 22_925, "It can write down every word that we say."),
]

Row = TypeVar("Row", bound=Base)


def make_router(settings: Settings, samples: Path) -> APIRouter:
    """Prepares everything, and offers addresses that only tests need."""
    samples.mkdir(parents=True)
    project_id = _prepare(settings, samples)
    make.make_video_with_sound(samples / "talk.mp4", SAMPLES / "two_voices.ogg")
    router = APIRouter(prefix="/api/v1/test")

    @router.post("/project")
    def copy_project() -> dict[str, str]:
        with session_scope() as session:
            return _copy_project(session, project_id)

    finished = make_clip(samples)

    @router.post("/finished")
    def add_finished(clip_id: uuid.UUID) -> dict[str, str]:
        """A finished file for this clip, without waiting for a real export."""
        with get_session_factory()() as session:
            render_id = _add_render(session, settings, clip_id, finished)
            session.commit()
            return {"render_id": render_id}

    @router.get("/samples")
    def list_samples() -> dict[str, str]:
        return {path.stem: str(path) for path in samples.glob("*.mp4")}

    return router


def _add_render(session: Session, settings: Settings, clip_id: uuid.UUID, file: Path) -> str:
    clip, render_id = session.get_one(Clip, clip_id), uuid.uuid4()
    storage = Storage(settings.data_dir)
    path = storage.export_path(clip.project_id, render_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(file, path)
    choices = editing.current_choices(session, clip)
    version = editing.save_version(session, settings, clip, choices)
    session.add(
        Render(
            id=render_id,
            clip_id=clip_id,
            version_id=version.id,
            width=1080,
            height=1920,
            frame_rate_num=25,
            frame_rate_den=1,
            quality="fast",
            path=storage.relative(path),
            size_bytes=path.stat().st_size,
            duration_ms=5_000,
        )
    )
    return str(render_id)


def _prepare(settings: Settings, samples: Path) -> uuid.UUID:
    tools = Tools()
    film = samples / "show.mp4"
    drawn_people.draw_film(tools, film, *drawn_people.small_show(tools, samples))
    upload = Storage(settings.data_dir).new_upload_path()
    shutil.copyfile(film, upload)
    with session_scope() as session:
        project, jobs = projects.create_from_upload(
            session,
            settings,
            upload=upload,
            file_name="The show.mp4",
            title="",
            facts=inspect_video(tools, film),
            sha256="0" * 64,
            allow_duplicate=True,
            language=None,  # type: ignore[arg-type]  # Its transcript is written below.
        )
        project_id = project.id
    dispatch.dispatch_all(jobs)
    _wait(project_id)
    with session_scope() as session:
        clip_id = _add_words_and_clips(session, project_id)
    with session_scope() as session:
        job = framing.request_framing(session, settings, session.get_one(Clip, clip_id))
        dispatch.dispatch_all([job])
    _wait(project_id)
    return project_id


def _wait(project_id: uuid.UUID) -> None:
    active = (JobStatus.PENDING, JobStatus.PROCESSING)
    for _ in range(600):
        with session_scope() as session:
            jobs = session.scalars(select(Job).where(Job.project_id == project_id)).all()
            if failed := [job for job in jobs if job.status == JobStatus.FAILED]:
                raise RuntimeError(f"{failed[0].stage}: {failed[0].error_message}")
            if not any(job.status in active for job in jobs):
                return
        time.sleep(0.2)
    raise RuntimeError("The prepared video was not ready after two minutes")


def _add_words_and_clips(session: Session, project_id: uuid.UUID) -> uuid.UUID:
    project = session.get_one(Project, project_id)
    project.language = Language.ENGLISH
    segments = []
    for speaker, start, end, text in SAID:
        words = text.split()
        letters = sum(len(word) + 1 for word in words)
        said, times = 0, [start]
        for word in words:
            said += len(word) + 1
            times.append(start + (end - start) * said // letters)
        segments.append(
            Segment(
                start_ms=start,
                end_ms=end,
                speaker=speaker,
                text=text,
                confidence=0.9,
                words=[
                    TranscriptWord(text=word, start_ms=a, end_ms=b, confidence=0.9)
                    for word, a, b in zip(words, times, times[1:], strict=False)
                ],
            )
        )
    made = TranscriptFile(
        language=Language.ENGLISH,
        duration_ms=LENGTH_MS,
        speakers=2,
        segments=segments,
        marks=[],
        runs=[],
    )
    transcript = save_transcript(session, project, made)
    session.flush()
    run = HighlightRun(
        project_id=project_id,
        transcript_id=transcript.id,
        min_ms=5_000,
        max_ms=30_000,
        wanted=5,
        possible=12,
        weights=Weights().model_dump(),
        report={"model": "a test", "device": "cpu", "seconds": 1.0},
    )
    session.add(run)
    session.flush()
    clip_id = uuid.uuid4()
    spans = [CLIP, (7_400, 17_600), (1_600, 12_800), (13_800, 23_200)]
    for position, (start, end) in enumerate(spans):
        text = " ".join(line for _, a, b, line in SAID if a >= start and b <= end)
        candidate = ClipCandidate(
            run_id=run.id,
            position=position,
            start_ms=start,
            end_ms=end,
            text=text,
            reason="It begins with a question.",
            measured={criterion.value: 0.6 for criterion in Criterion},
            headlines=[{"text": line, "source": "model"} for line in HEADLINES],
            total=88 - 9 * position,
            rank=position + 1,
            status=CandidateStatus.SUGGESTED if position else CandidateStatus.ACCEPTED,
        )
        session.add(candidate)
        session.flush()
        if position == 0:
            session.add(
                Clip(
                    id=clip_id,
                    project_id=project_id,
                    candidate_id=candidate.id,
                    title=TITLE,
                    start_ms=start,
                    end_ms=end,
                )
            )
    return clip_id


# Copies. Every test gets a project of its own, so that tests can run at the same time.


def _copy(session: Session, row: Row, **changes: Any) -> Row:
    """A new row with the same values and another ID."""
    kind = type(row)
    values = {
        column.key: getattr(row, column.key)
        for column in inspect(kind).column_attrs
        if column.key != "id"
    }
    new = kind(**(values | changes))
    session.add(new)
    session.flush()
    return new


def _copy_project(session: Session, project_id: uuid.UUID) -> dict[str, str]:
    """All files stay the same. Only the rows are new."""
    old = session.get_one(Project, project_id)
    project = _copy(session, old)
    for asset in session.scalars(select(MediaAsset).where(MediaAsset.project_id == old.id)):
        _copy(session, asset, project_id=project.id)
    for shot in session.scalars(select(Shot).where(Shot.project_id == old.id)):
        _copy(session, shot, project_id=project.id)
    transcript = session.scalars(select(Transcript).where(Transcript.project_id == old.id)).one()
    speakers: dict[uuid.UUID | None, uuid.UUID | None] = {None: None}
    copied = _copy(session, transcript, project_id=project.id)
    for speaker in transcript.speakers:
        speakers[speaker.id] = _copy(session, speaker, transcript_id=copied.id).id
    for segment in transcript.segments:
        new = _copy(
            session,
            segment,
            transcript_id=copied.id,
            speaker_id=speakers[segment.speaker_id],
        )
        for word in segment.words:
            _copy(session, word, segment_id=new.id)

    run = session.scalars(select(HighlightRun).where(HighlightRun.project_id == old.id)).one()
    new_run = _copy(session, run, project_id=project.id, transcript_id=copied.id)
    candidates = {row.id: _copy(session, row, run_id=new_run.id).id for row in run.candidates}
    clip = session.scalars(select(Clip).where(Clip.project_id == old.id)).one()
    assert clip.candidate_id is not None
    assert clip.framing is not None
    new_clip = _copy(
        session, clip, project_id=project.id, candidate_id=candidates[clip.candidate_id]
    )
    frame = _copy(session, clip.framing, clip_id=new_clip.id)
    for track in clip.framing.tracks:
        _copy(session, track, framing_id=frame.id, speaker_id=speakers[track.speaker_id])
    for part in clip.crop_parts:
        _copy(session, part, clip_id=new_clip.id)
    return {"project_id": str(project.id), "clip_id": str(new_clip.id)}
