"""Rules for the edit of a clip: from your choices to a plan, and its versions."""

import uuid
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import AppError, ConflictError, NotFoundError
from clipforge.db.models import AssetKind, CaptionTemplate, Clip, ClipVersion, MediaAsset
from clipforge.engines.edit.levels import SoundLevels, read_levels
from clipforge.engines.edit.plan import make_plan
from clipforge.engines.edit.styles import BUILT_IN, CaptionStyle
from clipforge.engines.edit.types import EditChoices, EditPlan
from clipforge.engines.speech.types import Filler, Mark, Segment, Span, TranscriptWord
from clipforge.engines.vision.types import Part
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
    return EditChoices(headline=clip.title[:120])


def current_choices(session: Session, clip: Clip) -> EditChoices:
    if not clip.versions:
        return first_choices(clip)
    choices = EditChoices.model_validate(clip.versions[-1].choices)
    try:
        find_style(session, choices.captions)
    except NotFoundError:
        # You deleted this caption style.
        return choices.model_copy(update={"captions": first_choices(clip).captions})
    return choices


def build_plan(session: Session, settings: Settings, clip: Clip, choices: EditChoices) -> EditPlan:
    """What these choices mean for the transcript and the vertical frame as they are now."""
    framing_service.get_framing(session, clip.id)
    source = find_source(settings, clip)
    segments, marks = _spoken(session, clip)
    headlines = [clip.title]
    if clip.candidate is not None:
        headlines += [headline["text"] for headline in clip.candidate.headlines]
    return make_plan(
        Span(start_ms=clip.start_ms, end_ms=clip.end_ms),
        size=(source.width, source.height),
        segments=segments,
        marks=marks,
        parts=_parts(clip),
        headlines=headlines,
        style=find_style(session, choices.captions),
        choices=choices,
        levels=_levels(settings, clip),
    )


def _spoken(session: Session, clip: Clip) -> tuple[list[Segment], list[Mark]]:
    """The newest transcript with your corrections. Without one, there is nothing to cut."""
    transcript, rows = get_sentences(session, clip.project_id, clip.start_ms, clip.end_ms)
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
    return segments, [m for m in marks if m.overlap_ms(clip.start_ms, clip.end_ms)]


def _parts(clip: Clip) -> list[Part]:
    return [framing_service.as_part(row) for row in clip.crop_parts]


def _levels(settings: Settings, clip: Clip) -> SoundLevels | None:
    audio = next((a for a in clip.project.assets if a.kind == AssetKind.AUDIO), None)
    if audio is None:
        return None
    try:
        path = Storage(settings.data_dir).absolute(audio.path)
        return read_levels(path, clip.start_ms, clip.end_ms)
    except (OSError, wave.Error):
        return None  # Then only the times of the words count.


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
