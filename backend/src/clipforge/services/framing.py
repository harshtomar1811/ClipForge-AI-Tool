"""Rules for the vertical frame: making it, changing it, and protecting your choices."""

import uuid
from collections.abc import Iterable, Sequence
from itertools import pairwise
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, ConflictError, NotFoundError
from clipforge.db.models import (
    AssetKind,
    Clip,
    ClipFraming,
    CropPart,
    FaceTrack,
    Job,
    JobQueue,
    JobStatus,
    MediaAsset,
    Project,
    Shot,
    Transcript,
)
from clipforge.db.types import utc_now
from clipforge.engines.edit.types import EditChoices
from clipforge.engines.vision.types import (
    PICTURE_MS,
    FramingFile,
    Layout,
    Part,
    Reason,
    Voice,
    Window,
)
from clipforge.jobs.stages.framing import FilmFacts, ShotsFile
from clipforge.schemas.framing import PartSnapshot
from clipforge.schemas.media import AssetResult
from clipforge.services import jobs as job_service
from clipforge.services.transcripts import get_transcript
from clipforge.storage.files import Storage

STAGE = "framing"
CHECK_VIDEO = "check_video"

ACTIVE = (JobStatus.PENDING, JobStatus.PROCESSING)

# Raise this after changing how clips are framed. It becomes part of the job, so that
# "Frame again" does new work.
RECIPE = 1

# Words closer together than this belong to one stretch of speech.
_SAME_SPEECH_MS = 400
# Pieces below this length would only flicker. They go to their neighbour.
SHORTEST_PART_MS = 200

_FRAMING_FILE, _CHECK_FILE = "framing.json", "check.mp4"


class NotFramedError(NotFoundError):
    code = "not_framed"


def film_facts(asset: MediaAsset) -> FilmFacts:
    if asset.width is None or asset.height is None or asset.frame_rate is None:
        raise ConflictError("This video has not been prepared completely. Prepare it again.")
    return FilmFacts(
        path=asset.path,
        width=asset.width,
        height=asset.height,
        rate_num=asset.frame_rate.numerator,
        rate_den=asset.frame_rate.denominator,
    )


# Camera cuts


def save_shots(session: Session, storage: Storage, project: Project, path: str) -> None:
    """Store the cuts as shots. Called by the worker when the step is done."""
    made = ShotsFile.model_validate_json(storage.absolute(path).read_text(encoding="utf-8"))
    for old in session.scalars(select(Shot).where(Shot.project_id == project.id)):
        session.delete(old)
    session.flush()
    starts = [0, *(cut.time_ms for cut in made.cuts)]
    ends = [*starts[1:], made.duration_ms]
    scores = [0.0, *(cut.score for cut in made.cuts)]
    session.add_all(
        Shot(project_id=project.id, position=i, start_ms=start, end_ms=end, score=score)
        for i, (start, end, score) in enumerate(zip(starts, ends, scores, strict=True))
    )


def _cuts_inside(session: Session, clip: Clip) -> list[int] | None:
    """The cuts of a clip, or None if nobody has looked for them yet."""
    starts = session.scalars(
        select(Shot.start_ms).where(Shot.project_id == clip.project_id).order_by(Shot.position)
    ).all()
    if not starts:
        return None
    return [start for start in starts if clip.start_ms < start < clip.end_ms]


# Making it


def get_clip(session: Session, clip_id: uuid.UUID) -> Clip:
    clip = session.get(Clip, clip_id)
    if clip is None:
        raise NotFoundError("This clip does not exist.")
    return clip


def jobs_of(session: Session, clip: Clip, stage: str) -> list[Job]:
    jobs = session.scalars(select(Job).where(Job.project_id == clip.project_id, Job.stage == stage))
    return [job for job in jobs if job.params.get("clip_id") == str(clip.id)]


def _start(
    session: Session,
    settings: Settings,
    clip: Clip,
    stage: str,
    queue: JobQueue,
    params: dict[str, Any],
) -> Job:
    """Create the job for one clip. The same work again is a new wish."""
    old = jobs_of(session, clip, stage)
    if any(job.status in ACTIVE for job in old):
        raise ConflictError("ClipForge is already working on this clip. Wait, or cancel it first.")
    for job in old:
        session.delete(job)
    session.flush()
    params = {"clip_id": str(clip.id), "recipe": RECIPE, **params}
    job, _ = job_service.create_job(
        session,
        stage=stage,
        queue=queue,
        params=params,
        stage_key=job_service.make_stage_key(stage, params),
        max_attempts=settings.job_max_attempts,
        project_id=clip.project_id,
    )
    return job


def request_framing(session: Session, settings: Settings, clip: Clip) -> Job:
    """Look for faces in this clip and plan its windows. Your own choices stay."""
    assets = {AssetKind(a.kind): a for a in clip.project.assets}
    preview, audio = assets.get(AssetKind.PREVIEW), assets.get(AssetKind.AUDIO)
    source = assets.get(AssetKind.STEADY) or assets.get(AssetKind.SOURCE)
    storage = Storage(settings.data_dir)
    if (
        preview is None
        or audio is None
        or source is None
        or not (storage.exists(preview.path) and storage.exists(audio.path))
    ):
        raise ConflictError("The preview of this video is missing. Prepare the video again first.")
    _widen(clip)
    transcript, voices = voices_in(session, clip)
    params = {
        "start_ms": clip.start_ms,
        "end_ms": clip.end_ms,
        "preview": film_facts(preview).model_dump(),
        "source": film_facts(source).model_dump(),
        "sound": audio.path,
        "cuts": _cuts_inside(session, clip),
        "voices": [voice.model_dump() for voice in voices],
        "transcript_id": str(transcript.id) if transcript else None,
        "output": storage.relative(storage.clip_path(clip.project_id, clip.id, _FRAMING_FILE)),
    }
    # The speaking model needs the graphics card, like all the other models.
    job = _start(session, settings, clip, STAGE, JobQueue.GPU, params)
    session.commit()
    return job


def _widen(clip: Clip) -> None:
    """You made the clip longer in the editor. Then the new pieces need a frame as well."""
    if clip.draft is None:
        return
    choices = EditChoices.model_validate(clip.draft.choices)
    if choices.start_ms is not None:
        clip.start_ms = min(clip.start_ms, choices.start_ms)
    if choices.end_ms is not None:
        clip.end_ms = max(clip.end_ms, choices.end_ms)


def request_all(session: Session, settings: Settings, project_id: uuid.UUID) -> list[Job]:
    """Frame every accepted clip that has no frame yet."""
    clips = session.scalars(
        select(Clip).where(Clip.project_id == project_id).order_by(Clip.start_ms)
    ).all()
    if not clips:
        raise ConflictError("Accept a clip first.")
    waiting = [
        clip
        for clip in clips
        if clip.framing is None
        and not any(job.status in ACTIVE for job in jobs_of(session, clip, STAGE))
    ]
    return [request_framing(session, settings, clip) for clip in waiting]


def voices_in(session: Session, clip: Clip) -> tuple[Transcript | None, list[Voice]]:
    """Who speaks when in this clip, from the newest transcript with your corrections."""
    try:
        transcript = get_transcript(session, clip.project_id)
    except NotFoundError:
        return None, []
    positions = {speaker.id: speaker.position for speaker in transcript.speakers}
    voices: list[Voice] = []
    for segment in transcript.segments:
        speaker = positions.get(segment.speaker_id) if segment.speaker_id else None
        for word in segment.words:
            if word.end_ms <= clip.start_ms or word.start_ms >= clip.end_ms:
                continue
            before = voices[-1] if voices else None
            if (
                before
                and before.speaker == speaker
                and word.start_ms - before.end_ms <= _SAME_SPEECH_MS
            ):
                end = max(before.end_ms, word.end_ms)
                voices[-1] = before.model_copy(update={"end_ms": end})
            else:
                voices.append(Voice(start_ms=word.start_ms, end_ms=word.end_ms, speaker=speaker))
    return transcript, voices


def save_framing(session: Session, storage: Storage, job: Job, result: dict[str, Any]) -> None:
    """Store a finished frame. Called by the worker, together with the end of the job."""
    path = AssetResult.model_validate(result).path
    clip = session.get(Clip, uuid.UUID(job.params["clip_id"]))
    if clip is None:
        # You removed the clip while its faces were searched.
        storage.absolute(path).unlink(missing_ok=True)
        return
    made = FramingFile.model_validate_json(storage.absolute(path).read_text(encoding="utf-8"))
    if clip.framing is not None:
        session.delete(clip.framing)
        session.flush()
    speakers: dict[int, uuid.UUID] = {}
    if job.params["transcript_id"]:
        transcript = session.get(Transcript, uuid.UUID(job.params["transcript_id"]))
        speakers = {s.position: s.id for s in transcript.speakers} if transcript else {}

    def time_of(picture: int) -> int:
        return made.start_ms + picture * PICTURE_MS

    session.add(
        ClipFraming(
            clip_id=clip.id,
            path=path,
            width=made.width,
            height=made.height,
            people=made.people,
            report=made.run.model_dump(mode="json"),
            created_at=utc_now(),
            tracks=[
                FaceTrack(
                    position=position,
                    shot=track.shot,
                    person=track.person,
                    speaker_id=speakers.get(made.voice_of.get(track.person, -1)),
                    start_ms=time_of(track.first),
                    end_ms=min(made.end_ms, time_of(track.first + len(track.boxes))),
                    talking=round(sum(track.talking) / max(1, len(track.talking)), 3),
                )
                for position, track in enumerate(made.tracks)
            ],
        )
    )
    protected = [part for part in clip.crop_parts if part.is_protected]
    for old in clip.crop_parts:
        if not old.is_protected:
            session.delete(old)
    for part in keep_protected(made.parts, protected):
        session.add(_new_part(clip.id, part))
    session.flush()


def _new_part(clip_id: uuid.UUID, part: Part) -> CropPart:
    return CropPart(
        clip_id=clip_id,
        start_ms=part.start_ms,
        end_ms=part.end_ms,
        layout=part.layout,
        people=part.people,
        windows=[window.model_dump(mode="json") for window in part.windows],
        reason=part.reason,
        confidence=part.confidence,
    )


def keep_protected(new: Sequence[Part], protected: Sequence[CropPart]) -> list[Part]:
    """The new parts, only where you have not decided yourself.

    A new part is cut where a protected one begins or ends. A tiny rest between two
    protected parts, or beside one, is given to the protected part.
    """
    free: list[Part] = list(new)
    for own in protected:
        rest: list[Part] = []
        for part in free:
            if part.end_ms <= own.start_ms or part.start_ms >= own.end_ms:
                rest.append(part)
                continue
            for start, end in ((part.start_ms, own.start_ms), (own.end_ms, part.end_ms)):
                if end > start:
                    rest.append(part.model_copy(update={"start_ms": start, "end_ms": end}))
        free = rest
    kept = []
    for part in free:
        neighbour = next(
            (p for p in protected if part.start_ms == p.end_ms or part.end_ms == p.start_ms), None
        )
        if part.length_ms >= SHORTEST_PART_MS or neighbour is None:
            kept.append(part)
        elif part.start_ms == neighbour.end_ms:
            neighbour.end_ms = part.end_ms
        else:
            neighbour.start_ms = part.start_ms
    return kept


# Changing it


def get_framing(session: Session, clip_id: uuid.UUID) -> tuple[Clip, ClipFraming]:
    clip = get_clip(session, clip_id)
    if clip.framing is None:
        raise NotFramedError("This clip has no vertical frame yet.")
    return clip, clip.framing


def read_file(storage: Storage, framing: ClipFraming) -> FramingFile:
    path = storage.absolute(framing.path)
    if not path.is_file():
        raise ConflictError("The file with the faces is missing. Frame this clip again.")
    return FramingFile.model_validate_json(path.read_text(encoding="utf-8"))


def get_part(session: Session, part_id: uuid.UUID, clip_id: uuid.UUID | None = None) -> CropPart:
    part = session.get(CropPart, part_id)
    if part is None or (clip_id is not None and part.clip_id != clip_id):
        raise NotFoundError("This part does not exist any more. Load the page again.")
    return part


def change_part(
    session: Session,
    settings: Settings,
    part: CropPart,
    layout: Layout,
    people: Sequence[int],
    place: tuple[float, float] | None,
) -> None:
    """Use your layout for this part. Later automatic runs do not touch it."""
    from clipforge.engines.vision.path import stay_at

    clip = part.clip
    framing = get_framing(session, clip.id)[1]
    windows: list[Window] = []
    match layout:
        case Layout.CENTRE:
            x, y = place or (0.5, 0.5)
            windows = [stay_at(x, y, framing.width / framing.height, part.start_ms)]
        case Layout.SINGLE | Layout.SPLIT:
            made = read_file(Storage(settings.data_dir), framing)
            windows = _follow_people(made, part, layout, people)
    part.layout = layout
    part.people = list(people) if layout in (Layout.SINGLE, Layout.SPLIT) else []
    part.windows = [window.model_dump(mode="json") for window in windows]
    part.reason = Reason.MANUAL
    part.confidence = 1.0
    part.is_manual = part.is_checked = True
    session.commit()


def _follow_people(
    made: FramingFile, part: CropPart, layout: Layout, people: Sequence[int]
) -> list[Window]:
    from clipforge.engines.vision.framing import plan_windows

    if layout == Layout.SPLIT and len(set(people)) != 2:
        raise AppError("A split screen needs two different people.")
    if layout == Layout.SINGLE and not people:
        raise AppError("Choose who should be in the picture.")
    windows = plan_windows(made, layout, people, part.start_ms, part.end_ms)
    if windows is None:
        raise AppError("This person cannot be seen in this part. Choose another layout.")
    return windows


def cut_part(session: Session, part: CropPart, time_ms: int) -> None:
    """Make two parts out of one, so that each can have its own layout."""
    if not (part.start_ms + SHORTEST_PART_MS <= time_ms <= part.end_ms - SHORTEST_PART_MS):
        raise ConflictError("Choose a moment further inside this part.")
    second = CropPart(
        clip_id=part.clip_id,
        start_ms=time_ms,
        end_ms=part.end_ms,
        layout=part.layout,
        people=list(part.people),
        windows=list(part.windows),
        reason=part.reason,
        confidence=part.confidence,
        # Otherwise the next automatic run would join them again.
        is_manual=True,
        is_checked=part.is_checked,
    )
    part.end_ms = time_ms
    part.is_manual = True
    session.add(second)
    _commit_parts(session, part.clip)


def check_part(session: Session, part: CropPart, *, is_checked: bool) -> None:
    part.is_checked = is_checked
    session.commit()


def reset_shot(session: Session, settings: Settings, part: CropPart) -> None:
    """Go back to what ClipForge chose, for the whole shot around this part."""
    clip, framing = get_framing(session, part.clip_id)
    made = read_file(Storage(settings.data_dir), framing)
    middle = (part.start_ms + part.end_ms) / 2
    shot = next((s for s in made.shots if s.start_ms <= middle < s.end_ms), made.shots[-1])
    # A part can reach over the border of a shot if the cuts were found differently
    # in the past. Then its other side becomes automatic as well.
    touched = [p for p in clip.crop_parts if p.start_ms < shot.end_ms and p.end_ms > shot.start_ms]
    start = min(p.start_ms for p in touched)
    end = max(p.end_ms for p in touched)
    for old in touched:
        session.delete(old)
    session.flush()
    session.add_all(_new_part(clip.id, piece) for piece in _between(made.parts, start, end))
    _commit_parts(session, clip)


def restore_parts(session: Session, clip: Clip, parts: Sequence[PartSnapshot]) -> None:
    """Go back to the layouts of a moment ago. The caller commits."""
    get_framing(session, clip.id)
    ordered = sorted(parts, key=lambda part: part.start_ms)
    if (
        not ordered
        or ordered[0].start_ms > clip.start_ms
        or ordered[-1].end_ms < clip.end_ms
        or any(a.end_ms != b.start_ms for a, b in pairwise(ordered))
        or any(part.end_ms <= part.start_ms for part in ordered)
    ):
        raise ConflictError("This clip was framed again. Load the page to see the new frame.")
    for old in clip.crop_parts:
        session.delete(old)
    session.flush()
    for part in ordered:
        row = _new_part(clip.id, part)
        row.is_manual, row.is_checked = part.is_manual, part.is_checked
        session.add(row)


def _commit_parts(session: Session, clip: Clip) -> None:
    session.commit()
    # The list was loaded before, and does not know about new rows.
    session.expire(clip, ["crop_parts"])


def _between(parts: Iterable[Part], start: int, end: int) -> list[Part]:
    return [
        part.model_copy(
            update={"start_ms": max(part.start_ms, start), "end_ms": min(part.end_ms, end)}
        )
        for part in parts
        if part.start_ms < end and part.end_ms > start
    ]


def as_part(row: CropPart) -> Part:
    return Part(
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        layout=Layout(row.layout),
        people=row.people,
        windows=[Window.model_validate(window) for window in row.windows],
        reason=Reason(row.reason),
        confidence=row.confidence,
    )


# The check video


def request_check_video(session: Session, settings: Settings, clip_id: uuid.UUID) -> Job:
    """Draw what ClipForge saw, with the layouts as they are now."""
    clip, framing = get_framing(session, clip_id)
    storage = Storage(settings.data_dir)
    preview = next((a for a in clip.project.assets if a.kind == AssetKind.PREVIEW), None)
    if preview is None or not storage.exists(framing.path):
        raise ConflictError("The file with the faces is missing. Frame this clip again.")
    params = {
        "framing": framing.path,
        # A new search has the same path but another ID.
        "made_from": str(framing.id),
        "preview": film_facts(preview).model_dump(),
        "parts": [as_part(row).model_dump(mode="json") for row in clip.crop_parts],
        "names": people_names(framing),
        "output": storage.relative(storage.clip_path(clip.project_id, clip.id, _CHECK_FILE)),
    }
    job = _start(session, settings, clip, CHECK_VIDEO, JobQueue.CPU, params)
    session.commit()
    return job


def find_check_video(session: Session, settings: Settings, clip_id: uuid.UUID) -> tuple[Clip, Any]:
    clip = get_clip(session, clip_id)
    path = Storage(settings.data_dir).clip_path(clip.project_id, clip.id, _CHECK_FILE)
    done = any(job.status == JobStatus.COMPLETED for job in jobs_of(session, clip, CHECK_VIDEO))
    if not done or not path.is_file():
        raise NotFoundError("There is no check video yet.")
    return clip, path


def people_names(framing: ClipFraming) -> list[str]:
    """The name of the voice if it is known, else a number."""
    names = [f"Person {number + 1}" for number in range(framing.people)]
    for track in framing.tracks:
        if track.speaker is not None:
            names[track.person] = track.speaker.label
    return names
