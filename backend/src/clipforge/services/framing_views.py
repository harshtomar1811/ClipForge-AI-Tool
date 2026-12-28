"""Turns vertical frames into the shapes of the API."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import NotFoundError
from clipforge.db.models import CropPart
from clipforge.engines.speech.types import RunReport
from clipforge.engines.vision.types import (
    PICTURE_MS,
    UNCERTAIN,
    FramingFile,
    Layout,
    Reason,
    Window,
)
from clipforge.schemas.framing import CropRead, FaceRead, PartRead, PersonRead
from clipforge.services import framing as framing_service
from clipforge.storage.files import Storage

EXPLANATIONS = {
    Reason.ONE_PERSON: "Only one person is visible",
    Reason.SPEAKER: "This person speaks",
    Reason.GROUP: "All of them fit into one picture",
    Reason.BOTH_TALK: "Both talk at the same time",
    Reason.NO_FACE: "No face is visible, so nothing is cut off",
    Reason.SCREEN: "This looks like a screen, so nothing is cut off",
    Reason.UNCLEAR: "It is not clear who speaks",
    Reason.SMALL_FACES: "The faces are too small to see who speaks",
    Reason.MANUAL: "You chose this",
}

# The page draws the boxes. Every third picture is enough for the eye.
_STEP = 3


def read_crop(session: Session, settings: Settings, clip_id: uuid.UUID) -> CropRead:
    clip, framing = framing_service.get_framing(session, clip_id)
    made = framing_service.read_file(Storage(settings.data_dir), framing)
    with_voice = {t.person for t in framing.tracks if t.speaker_id is not None}
    try:
        path = framing_service.find_check_video(session, settings, clip_id)[1]
        check_video_at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except NotFoundError:
        check_video_at = None
    return CropRead(
        clip_id=clip.id,
        project_id=clip.project_id,
        title=clip.title,
        start_ms=clip.start_ms,
        end_ms=clip.end_ms,
        width=framing.width,
        height=framing.height,
        created_at=framing.created_at,
        people=[
            PersonRead(number=number, name=name, has_voice=number in with_voice)
            for number, name in enumerate(framing_service.people_names(framing))
        ],
        faces=[
            FaceRead(
                person=track.person,
                start_ms=made.start_ms + track.first * PICTURE_MS,
                step_ms=_STEP * PICTURE_MS,
                boxes=[(x, y, w, h) for x, y, w, h, _ in track.boxes[::_STEP]],
                talking=track.talking[::_STEP],
            )
            for track in made.tracks
        ],
        shots=made.shots,
        parts=[_read_part(row, made) for row in clip.crop_parts],
        report=RunReport.model_validate(framing.report),
        check_video_at=check_video_at,
    )


def _read_part(row: CropPart, made: FramingFile) -> PartRead:
    reason = Reason(row.reason)
    first = (row.start_ms - made.start_ms) / PICTURE_MS
    last = (row.end_ms - made.start_ms) / PICTURE_MS
    return PartRead(
        id=row.id,
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        layout=Layout(row.layout),
        people=row.people,
        windows=[Window.model_validate(window) for window in row.windows],
        reason=reason,
        explanation=EXPLANATIONS[reason],
        confidence=row.confidence,
        needs_check=needs_check(row),
        is_manual=row.is_manual,
        is_checked=row.is_checked,
        visible=sorted(
            {
                track.person
                for track in made.tracks
                if track.first < last and track.first + len(track.boxes) > first
            }
        ),
    )


def needs_check(row: CropPart) -> bool:
    return Reason(row.reason) in UNCERTAIN and not row.is_checked
