"""Decides which stage runs next for a project.

The order is not written down as a fixed list. Each step says what it needs, and
a step may start as soon as those files exist:

    download -> steady -> audio -> transcribe -> transcript
         |          |         \\---> speakers ---/
         |          \\--> preview -> shots
         \\-> thumbnail

`download` only happens for links, and `steady` only for videos with an uneven
frame rate. `speakers` needs a model that you install with an access key, and is
left out without it. A step whose result already exists is skipped.
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import AppError
from clipforge.db.models import (
    AssetKind,
    Job,
    JobQueue,
    JobStatus,
    MediaAsset,
    Project,
    SourceType,
)
from clipforge.engines.highlights.types import Wish
from clipforge.engines.media.encoders import gpu_encoding_works
from clipforge.engines.media.tools import Tools
from clipforge.engines.media.youtube import find_video_id
from clipforge.engines.speech.models import SPEAKER_MODEL, ModelStore
from clipforge.engines.speech.types import Language, TranscriptFile
from clipforge.schemas.media import AssetResult, SourceFacts
from clipforge.services import framing, highlights, renders
from clipforge.services import jobs as job_service
from clipforge.services.transcripts import save_transcript
from clipforge.storage.files import Storage

logger = logging.getLogger(__name__)

# The name of this wish in `import_options` of a project.
FIND_CLIPS = "find_clips"

Assets = dict[AssetKind, MediaAsset]


@dataclass(frozen=True, slots=True)
class Situation:
    """Everything that decides which steps a project needs."""

    project: Project
    assets: Assets
    has_speaker_model: bool


@dataclass(frozen=True, slots=True)
class Step:
    """One step of the pipeline."""

    stage: str
    label: str
    makes: AssetKind
    file_name: str
    # Does this project need the step at all? None means: not known yet.
    applies: Callable[[Situation], bool | None]
    # Which files does the step read? None means: something does not exist yet.
    reads: Callable[[Situation], Sequence[MediaAsset] | None]
    # Raise this number after changing how the file is made. Old results then no longer
    # match, and "Make again" replaces them.
    recipe: int = 1
    # Large encodes use the graphics card when it can encode.
    encodes_video: bool = False
    # Speech models always wait for their turn on the graphics card, also when they
    # run on the processor: two at once would need too much memory.
    runs_ai_model: bool = False


def _is_uneven(now: Situation) -> bool | None:
    source = now.assets.get(AssetKind.SOURCE)
    return bool(source.details["variable_frame_rate"]) if source else None


def _wants_transcript(now: Situation) -> bool:
    return now.project.language is not None


def _wants_speakers(now: Situation) -> bool:
    return _wants_transcript(now) and now.project.speaker_count != 1 and now.has_speaker_model


def _files(now: Situation, *kinds: AssetKind) -> list[MediaAsset] | None:
    found = [now.assets[kind] for kind in kinds if kind in now.assets]
    return found if len(found) == len(kinds) else None


def _working_video(now: Situation) -> list[MediaAsset] | None:
    """The video that all later steps read: the steady copy if one is needed."""
    return _files(now, AssetKind.STEADY if _is_uneven(now) else AssetKind.SOURCE)


def _words_and_speakers(now: Situation) -> list[MediaAsset] | None:
    if _wants_speakers(now):
        return _files(now, AssetKind.WORDS, AssetKind.SPEAKERS)
    return _files(now, AssetKind.WORDS)


def _always(_: Situation) -> bool:
    return True


STEPS = (
    Step(
        stage="download",
        label="Download the video",
        makes=AssetKind.SOURCE,
        file_name="",
        applies=lambda now: now.project.source_type == SourceType.YOUTUBE,
        reads=lambda _: None,
    ),
    Step(
        stage="thumbnail",
        label="Choose a picture",
        makes=AssetKind.THUMBNAIL,
        file_name="thumbnail.jpg",
        applies=_always,
        reads=lambda now: _files(now, AssetKind.SOURCE),
    ),
    Step(
        stage="steady",
        label="Even out the frame rate",
        makes=AssetKind.STEADY,
        file_name="steady.mp4",
        applies=_is_uneven,
        reads=lambda now: _files(now, AssetKind.SOURCE),
        encodes_video=True,
    ),
    Step(
        stage="audio",
        label="Extract the sound",
        makes=AssetKind.AUDIO,
        file_name="audio.wav",
        applies=_always,
        reads=_working_video,
    ),
    Step(
        stage="preview",
        label="Make the preview",
        makes=AssetKind.PREVIEW,
        file_name="preview.mp4",
        applies=_always,
        reads=_working_video,
        encodes_video=True,
    ),
    Step(
        stage="shots",
        label="Find the camera cuts",
        makes=AssetKind.SHOTS,
        file_name="shots.json",
        applies=_always,
        reads=lambda now: _files(now, AssetKind.PREVIEW),
    ),
    Step(
        stage="transcribe",
        label="Write down the words",
        makes=AssetKind.WORDS,
        file_name="words.json",
        applies=_wants_transcript,
        reads=lambda now: _files(now, AssetKind.AUDIO),
        recipe=2,  # 1 gave wrong times to words when two clips touched.
        runs_ai_model=True,
    ),
    Step(
        stage="speakers",
        label="Tell the speakers apart",
        makes=AssetKind.SPEAKERS,
        file_name="speakers.json",
        applies=_wants_speakers,
        reads=lambda now: _files(now, AssetKind.AUDIO),
        runs_ai_model=True,
    ),
    Step(
        stage="transcript",
        label="Build the transcript",
        makes=AssetKind.TRANSCRIPT,
        file_name="transcript.json",
        applies=_wants_transcript,
        reads=_words_and_speakers,
    ),
)

SPEECH_STAGES = ("transcribe", "speakers", "transcript")

LABELS = {step.stage: step.label for step in STEPS} | {
    "self_test": "Self-test",
    highlights.STAGE: "Find the best moments",
    framing.STAGE: "Frame a clip",
    framing.CHECK_VIDEO: "Draw the check video",
    renders.STAGE: "Export a clip",
}

# You start these yourself, for a video that is ready. They do not belong to preparing it,
# and if one fails, the video is still fine.
SIDE_STAGES = (highlights.STAGE, framing.STAGE, framing.CHECK_VIDEO, renders.STAGE)


def look_at(settings: Settings, project: Project, assets: Assets) -> Situation:
    store = ModelStore(settings.model_dir)
    return Situation(project, assets, store.is_installed(SPEAKER_MODEL.name))


class Pipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = Storage(settings.data_dir)
        # Asked here, before any database change begins. The first test takes about
        # a second, and nothing else could write during that time.
        self._encodes_on_gpu = gpu_encoding_works(Tools.from_settings(settings))

    def advance(self, session: Session, project: Project, *, again: bool = False) -> list[Job]:
        """Create every job that can start now. The caller sends them to the queue.

        With `again`, failed and cancelled steps get another chance, and finished
        steps are repeated if their file has disappeared.
        """
        now = look_at(self.settings, project, load_assets(session, project))
        started = []
        for step in STEPS:
            if not step.applies(now):
                continue
            params = self.params(step, now)
            if params is None:
                continue  # Its input does not exist yet.
            job, is_new = job_service.create_job(
                session,
                stage=step.stage,
                queue=self._queue(step),
                params=params,
                stage_key=job_service.make_stage_key(step.stage, params),
                max_attempts=self.settings.job_max_attempts,
                project_id=project.id,
            )
            if is_new or (again and self._should_repeat(session, step, job, now.assets)):
                started.append(job)
        return started

    def finish_step(
        self, session: Session, job_id: uuid.UUID, stage: str, result: dict[str, Any]
    ) -> list[Job]:
        """Save what a stage made, and create the jobs that were waiting for it."""
        job = job_service.get_job(session, job_id)
        if job.project_id is None:
            return []
        if stage in SIDE_STAGES:
            if stage == highlights.STAGE:
                highlights.save_highlights(session, self.storage, job, result)
            elif stage == framing.STAGE:
                framing.save_framing(session, self.storage, job, result)
            elif stage == renders.STAGE:
                renders.save_render(session, self.storage, job, result)
            return []
        project = session.get_one(Project, job.project_id)
        step = next(step for step in STEPS if step.stage == stage)
        made = AssetResult.model_validate(result)
        if made.title and project.title == project.source_name:
            project.title = made.title  # You gave no name, so use the video's own.

        old = load_assets(session, project).get(step.makes)
        if old is not None:
            session.delete(old)
            session.flush()
        session.add(
            MediaAsset(project_id=project.id, kind=step.makes, **made.model_dump(exclude={"title"}))
        )
        session.flush()
        if step.makes == AssetKind.TRANSCRIPT:
            text = self.storage.absolute(made.path).read_text(encoding="utf-8")
            save_transcript(session, project, TranscriptFile.model_validate_json(text))
            return [*self.advance(session, project), *self._find_clips(session, project)]
        elif step.makes == AssetKind.SHOTS:
            framing.save_shots(session, self.storage, project, made.path)
        return self.advance(session, project)

    def _find_clips(self, session: Session, project: Project) -> list[Job]:
        """Go on with the search for clips, if you wished that when you added the video."""
        wish = project.import_options.get(FIND_CLIPS)
        if wish is None:
            return []
        # Only once. A second transcript should not start a search by surprise.
        project.import_options = {
            key: value for key, value in project.import_options.items() if key != FIND_CLIPS
        }
        try:
            return [
                highlights.create_search(
                    session, self.settings, project.id, Wish.model_validate(wish)
                )
            ]
        except AppError as error:
            # For example: nobody speaks in this video. The transcript is still fine.
            logger.info("No search for clips", extra={"reason": error.message})
            return []

    def params(self, step: Step, now: Situation) -> dict[str, Any] | None:
        """What the stage gets to know. Different values mean different work."""
        project = now.project
        if step.stage == "download":
            return {
                "project_id": str(project.id),
                "video_id": find_video_id(project.source_name),
                "max_height": project.import_options.get("max_height", 1080),
            }
        sources = step.reads(now)
        if sources is None:
            return None
        params: dict[str, Any] = {
            "input": sources[0].path,
            "output": self.storage.relative(self.storage.work_path(project.id, step.file_name)),
            "recipe": step.recipe,
        }
        match step.stage:
            case "transcribe":
                params["language"] = project.language
                params["models"] = {
                    Language.ENGLISH: self.settings.english_model,
                    Language.HINDI: self.settings.hindi_model,
                    Language.HINGLISH: self.settings.hinglish_model,
                }
            case "shots":
                params["film"] = framing.film_facts(sources[0]).model_dump()
                params["duration_ms"] = sources[0].duration_ms
            case "speakers":
                params["speaker_count"] = project.speaker_count
            case "transcript":
                params["speakers"] = sources[1].path if len(sources) > 1 else None
                # New words have the same path but another ID, and need a new transcript.
                params["made_from"] = [str(source.id) for source in sources]
            case _:
                params["facts"] = SourceFacts.of(sources[0]).model_dump()
        return params

    def _queue(self, step: Step) -> JobQueue:
        if step.runs_ai_model or (step.encodes_video and self._encodes_on_gpu):
            return JobQueue.GPU
        return JobQueue.CPU

    def _should_repeat(self, session: Session, step: Step, job: Job, assets: Assets) -> bool:
        if job.status == JobStatus.COMPLETED:
            asset = assets.get(step.makes)
            if asset is not None and self.storage.exists(asset.path):
                return False
            logger.info("A finished file is missing, making it again", extra={"stage": step.stage})
        return job_service.restart_job(
            session, job.id, extra_attempts=self.settings.job_max_attempts
        )


def load_assets(session: Session, project: Project) -> Assets:
    rows = session.scalars(select(MediaAsset).where(MediaAsset.project_id == project.id))
    return {AssetKind(asset.kind): asset for asset in rows}
