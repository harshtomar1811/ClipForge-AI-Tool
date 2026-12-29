"""Rules for the edit of a clip: from your choices to a plan, drafts, and versions."""

import uuid
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, ConflictError, NotFoundError
from clipforge.db.models import (
    AssetKind,
    CaptionTemplate,
    Clip,
    ClipDraft,
    ClipVersion,
    MediaAsset,
)
from clipforge.db.types import utc_now
from clipforge.engines.edit.levels import SoundLevels, read_levels
from clipforge.engines.edit.plan import make_plan
from clipforge.engines.edit.styles import BUILT_IN, CaptionStyle
from clipforge.engines.edit.types import SHORTEST_CLIP_MS, EditChoices, EditPlan
from clipforge.engines.speech.types import Filler, Mark, Segment, Span, TranscriptWord
from clipforge.engines.vision.types import Part
from clipforge.schemas.framing import PartSnapshot
from clipforge.services import framing as framing_service
from clipforge.services.transcripts import get_sentences
from clipforge.storage.files import Storage

# More pictures than this look the same on a phone and only make files larger.
_HIGHEST_RATE = Fraction(60)


def get_clip(session: Session, clip_id: uuid.UUID) -> Clip:
    return framing_service.get_clip(session, clip_id)


@dataclass(frozen=True, slots=True)
class Source:
    """The video that exports are made from: the steady copy if there is one."""

    asset: MediaAsset
    width: int
    height: int
    rate: Fraction


def find_source(settings: Settings, clip: Clip) -> Source:
    assets = {AssetKind(a.kind): a for a in clip.project.assets}
    asset = assets.get(AssetKind.STEADY) or assets.get(AssetKind.SOURCE)
    if (
        asset is None
        or not asset.width
        or not asset.height
        or not asset.frame_rate
        or not Storage(settings.data_dir).exists(asset.path)
    ):
        raise ConflictError("The original video is missing, so no clip can be made from it.")
    return Source(asset, asset.width, asset.height, min(asset.frame_rate, _HIGHEST_RATE))


# From choices to a plan


def first_choices(clip: Clip) -> EditChoices:
    """What a new clip begins with. The headline is the one you accepted."""
    return EditChoices(start_ms=clip.start_ms, end_ms=clip.end_ms, headline=clip.title[:120])


def current_choices(session: Session, clip: Clip) -> EditChoices:
    """What you changed last, saved by yourself or by the page."""
    if clip.draft is not None:
        return usable(session, clip, EditChoices.model_validate(clip.draft.choices))
    if clip.versions:
        return version_choices(session, clip, clip.versions[-1])
    return first_choices(clip)


def version_choices(session: Session, clip: Clip, version: ClipVersion) -> EditChoices:
    """The choices of an old version, so that you can go on from there."""
    choices = EditChoices.model_validate(version.choices)
    if choices.start_ms is None or choices.end_ms is None:
        # From before clips could be trimmed. The plan knows what was exported.
        plan = version.plan
        choices = choices.model_copy(
            update={"start_ms": plan["start_ms"], "end_ms": plan["end_ms"]}
        )
    return usable(session, clip, choices)


def usable(session: Session, clip: Clip, choices: EditChoices) -> EditChoices:
    """The same choices without anything that is gone or left open."""
    changes: dict[str, object] = {}
    try:
        find_style(session, choices.captions)
    except NotFoundError:
        # You deleted this caption style.
        changes["captions"] = first_choices(clip).captions
    if choices.start_ms is None:
        changes["start_ms"] = clip.start_ms
    if choices.end_ms is None:
        changes["end_ms"] = clip.end_ms
    return choices.model_copy(update=changes)


def clip_span(clip: Clip, choices: EditChoices, video_ms: int | None) -> Span:
    """Where the clip begins and ends now."""
    start = clip.start_ms if choices.start_ms is None else choices.start_ms
    end = clip.end_ms if choices.end_ms is None else choices.end_ms
    if video_ms is not None:
        end = min(end, video_ms)
    if end - start < SHORTEST_CLIP_MS:
        raise AppError("A clip must be at least one second long, and lie inside of the video.")
    return Span(start_ms=start, end_ms=end)


def build_plan(session: Session, settings: Settings, clip: Clip, choices: EditChoices) -> EditPlan:
    """What these choices mean for the transcript and the vertical frame as they are now."""
    framing_service.get_framing(session, clip.id)
    source = find_source(settings, clip)
    span = clip_span(clip, choices, source.asset.duration_ms)
    segments, marks = _spoken(session, clip, span)
    headlines = [clip.title]
    if clip.candidate is not None:
        headlines += [headline["text"] for headline in clip.candidate.headlines]
    return make_plan(
        span,
        size=(source.width, source.height),
        segments=segments,
        marks=marks,
        parts=_parts(clip),
        headlines=headlines,
        style=choose_style(session, choices),
        choices=choices,
        levels=_levels(settings, clip, span),
    )


def _spoken(session: Session, clip: Clip, span: Span) -> tuple[list[Segment], list[Mark]]:
    """The newest transcript with your corrections. Without one, there is nothing to cut."""
    transcript, rows = get_sentences(session, clip.project_id, span.start_ms, span.end_ms)
    if transcript is None:
        return [], []
    positions = {speaker.id: speaker.position for speaker in transcript.speakers}
    segments = [
        Segment(
            start_ms=row.start_ms,
            end_ms=row.end_ms,
            speaker=positions.get(row.speaker_id) if row.speaker_id else None,
            text=row.text,
            confidence=row.confidence,
            words=[
                TranscriptWord(
                    start_ms=word.start_ms,
                    end_ms=word.end_ms,
                    text=word.text,
                    confidence=word.confidence or 0.0,
                    filler=Filler(word.filler) if word.filler else None,
                )
                for word in row.words
            ],
        )
        for row in rows
    ]
    marks = [Mark.model_validate(mark) for mark in transcript.marks]
    return segments, [m for m in marks if m.overlap_ms(span.start_ms, span.end_ms)]


def _parts(clip: Clip) -> list[Part]:
    return [framing_service.as_part(row) for row in clip.crop_parts]


def _levels(settings: Settings, clip: Clip, span: Span) -> SoundLevels | None:
    audio = next((a for a in clip.project.assets if a.kind == AssetKind.AUDIO), None)
    if audio is None:
        return None
    try:
        path = Storage(settings.data_dir).absolute(audio.path)
        return read_levels(path, span.start_ms, span.end_ms)
    except (OSError, wave.Error):
        return None  # Then only the times of the words count.


# Drafts


class EditConflictError(ConflictError):
    code = "edit_conflict"


def save_draft(
    session: Session,
    settings: Settings,
    clip: Clip,
    choices: EditChoices,
    *,
    revision: int,
    editor: str,
    parts: Sequence[PartSnapshot] | None = None,
) -> ClipDraft:
    """Keep what you are changing. `revision` is the last one that your page knows.

    If another page has saved since then, nothing is overwritten and the page can ask you.
    A page may repeat its own save, because it cannot know if an answer got lost.
    """
    source = find_source(settings, clip)
    clip_span(clip, choices, source.asset.duration_ms)
    find_style(session, choices.captions)
    # Locks the row on PostgreSQL. SQLite allows only one writer in any case.
    draft = session.get(ClipDraft, clip.id, with_for_update=True, populate_existing=True)
    data = choices.model_dump(mode="json")
    if draft is None:
        if revision != 0:
            raise EditConflictError("This clip was changed in another place.")
        draft = ClipDraft(clip_id=clip.id, revision=0)
        session.add(draft)
    elif draft.revision != revision and draft.editor != editor and draft.choices != data:
        raise EditConflictError(
            "You changed this clip in another tab.", details={"revision": draft.revision}
        )
    draft.choices = data
    draft.revision += 1
    draft.editor = editor
    draft.updated_at = utc_now()
    if parts is not None:
        framing_service.restore_parts(session, clip, parts)
    try:
        session.commit()
    except IntegrityError as error:
        # Two pages saved this clip for the first time, in the same moment.
        session.rollback()
        raise EditConflictError("You changed this clip in another tab.") from error
    session.expire(clip, ["draft", "crop_parts"])
    return draft


# Versions


def save_version(
    session: Session, settings: Settings, clip: Clip, choices: EditChoices
) -> ClipVersion:
    """Keep these choices. Nothing new is stored if nothing has changed."""
    plan = build_plan(session, settings, clip, choices)
    newest = clip.versions[-1] if clip.versions else None
    if (
        newest is not None
        and EditPlan.model_validate(newest.plan) == plan
        and EditChoices.model_validate(newest.choices) == choices
    ):
        return newest
    version = ClipVersion(
        clip_id=clip.id,
        number=newest.number + 1 if newest else 1,
        choices=choices.model_dump(mode="json"),
        plan=plan.model_dump(mode="json"),
    )
    session.add(version)
    session.commit()
    session.expire(clip, ["versions"])
    return version


def get_version(clip: Clip, number: int) -> ClipVersion:
    version = next((v for v in clip.versions if v.number == number), None)
    if version is None:
        raise NotFoundError("This version does not exist.")
    return version


# Caption styles


def choose_style(session: Session, choices: EditChoices) -> CaptionStyle | None:
    """The style of the captions, with your changes for this clip."""
    style = find_style(session, choices.captions)
    return style if style is None or choices.look is None else choices.look


def find_style(session: Session, key: str | None) -> CaptionStyle | None:
    """The style with this ID. Built-in ones have a name as ID, and yours a number."""
    if key is None:
        return None
    if key in BUILT_IN:
        return BUILT_IN[key][1]
    template = get_template(session, key)
    return CaptionStyle.model_validate(template.style)


def list_templates(session: Session) -> Sequence[CaptionTemplate]:
    return session.scalars(select(CaptionTemplate).order_by(CaptionTemplate.name)).all()


def get_template(session: Session, key: str) -> CaptionTemplate:
    try:
        template = session.get(CaptionTemplate, uuid.UUID(key))
    except ValueError:
        template = None
    if template is None:
        raise NotFoundError("This caption style does not exist any more. Choose another one.")
    return template


def save_template(session: Session, name: str, style: CaptionStyle) -> CaptionTemplate:
    template = CaptionTemplate(name=name, style=style.model_dump(mode="json"))
    session.add(template)
    session.commit()
    return template


def change_template(
    session: Session, key: str, name: str | None, style: CaptionStyle | None
) -> CaptionTemplate:
    """Clips that are finished keep the old look: their plan holds a copy of the style."""
    if key in BUILT_IN:
        raise AppError("Built-in styles cannot be changed. Save your own copy instead.")
    template = get_template(session, key)
    if name is not None:
        template.name = name
    if style is not None:
        template.style = style.model_dump(mode="json")
    session.commit()
    return template


def delete_template(session: Session, key: str) -> None:
    if key in BUILT_IN:
        raise AppError("Built-in styles cannot be deleted.")
    session.delete(get_template(session, key))
    session.commit()
