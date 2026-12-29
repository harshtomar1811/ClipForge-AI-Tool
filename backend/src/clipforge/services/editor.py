"""What the editor needs around a clip: words, waves and camera cuts."""

import wave
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from clipforge.core.config import Settings
from clipforge.core.errors import NotFoundError
from clipforge.db.models import AssetKind, Clip, ClipDraft, Shot
from clipforge.engines.edit import styles
from clipforge.engines.edit.fonts import LABELS, load_font
from clipforge.engines.edit.levels import PEAK_STEP_MS, read_peaks
from clipforge.engines.edit.styles import FontName
from clipforge.engines.speech.types import Filler
from clipforge.schemas.editor import (
    CaptionOptions,
    ColourRead,
    FontRead,
    LimitRead,
    RecentClip,
    TimelineRead,
    TimelineSentence,
    TimelineWord,
)
from clipforge.services import editing
from clipforge.services.clip_pictures import picture_address
from clipforge.services.export_views import read_render
from clipforge.services.transcripts import get_sentences
from clipforge.storage.files import Storage

# So much of the video is shown before and after the clip, for making it longer.
_AROUND_MS = 15_000


def read_timeline(
    session: Session, settings: Settings, clip: Clip, around_ms: int = _AROUND_MS
) -> TimelineRead:
    source = editing.find_source(settings, clip)
    video_ms = source.asset.duration_ms or clip.end_ms
    choices = editing.current_choices(session, clip)
    span = editing.clip_span(clip, choices, video_ms)
    start = max(0, min(clip.start_ms, span.start_ms) - around_ms)
    end = min(video_ms, max(clip.end_ms, span.end_ms) + around_ms)

    transcript, rows = get_sentences(session, clip.project_id, start, end)
    names = {speaker.id: speaker.label for speaker in transcript.speakers} if transcript else {}
    cuts = session.scalars(
        select(Shot.start_ms)
        .where(Shot.project_id == clip.project_id, Shot.start_ms > start, Shot.start_ms < end)
        .order_by(Shot.start_ms)
    ).all()
    audio = next((a for a in clip.project.assets if a.kind == AssetKind.AUDIO), None)
    return TimelineRead(
        start_ms=start,
        end_ms=end,
        video_ms=video_ms,
        sentences=[
            TimelineSentence(
                id=row.id,
                speaker=names.get(row.speaker_id) if row.speaker_id else None,
                text=row.text,
                words=[
                    TimelineWord(
                        text=word.text,
                        start_ms=word.start_ms,
                        end_ms=word.end_ms,
                        filler=Filler(word.filler) if word.filler else None,
                    )
                    for word in row.words
                ],
            )
            for row in rows
        ],
        step_ms=PEAK_STEP_MS,
        peaks=_peaks(Storage(settings.data_dir).absolute(audio.path), start, end) if audio else [],
        camera_cuts=list(cuts),
    )


def _peaks(path: Path, start_ms: int, end_ms: int) -> list[int]:
    try:
        return read_peaks(path, start_ms, end_ms)
    except (OSError, wave.Error):
        return []  # Without the sound file there are no waves, and the rest still works.


def read_caption_options() -> CaptionOptions:
    return CaptionOptions(
        fonts=[
            FontRead(
                name=name,
                label=LABELS[name],
                address=f"/api/v1/fonts/{name}",
                ascent=load_font(name).ascent,
                descent=load_font(name).descent,
            )
            for name in FontName
        ],
        colours=[ColourRead(name=name, value=value) for name, value in styles.COLOURS.items()],
        size=LimitRead(smallest=styles.SMALLEST_SIZE, largest=styles.LARGEST_SIZE),
        position=LimitRead(smallest=styles.HIGHEST_POSITION, largest=styles.LOWEST_POSITION),
        outline=LimitRead(smallest=0, largest=styles.WIDEST_OUTLINE),
        most_words=LimitRead(smallest=1, largest=styles.MOST_WORDS),
    )


def find_font(name: str) -> Path:
    try:
        return load_font(FontName(name)).path
    except ValueError as error:
        raise NotFoundError("This font does not exist.") from error


def list_recent(session: Session, settings: Settings, limit: int) -> list[RecentClip]:
    """The clips of all projects that you worked on last."""
    changed = func.coalesce(ClipDraft.updated_at, Clip.created_at)
    clips: Sequence[Clip] = session.scalars(
        select(Clip)
        .outerjoin(ClipDraft)
        .options(
            selectinload(Clip.project),
            selectinload(Clip.draft),
            selectinload(Clip.crop_parts),
            selectinload(Clip.renders),
        )
        .order_by(changed.desc(), Clip.id)
        .limit(limit)
    ).all()
    recent = []
    for clip in clips:
        finished = next((render for render in clip.renders if render.path is not None), None)
        span = editing.clip_span(clip, editing.current_choices(session, clip), None)
        recent.append(
            RecentClip(
                id=clip.id,
                project_id=clip.project_id,
                project_title=clip.project.title,
                title=clip.title,
                length_ms=span.length_ms,
                is_framed=clip.framing is not None,
                is_edited=clip.draft is not None or bool(clip.versions),
                changed_at=clip.draft.updated_at if clip.draft else clip.created_at,
                picture=picture_address(clip),
                render=read_render(finished) if finished else None,
            )
        )
    return recent
