"""Small pictures for lists: one moment of a video, or of a clip in its vertical frame."""

import hashlib
import json
import uuid

from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.core.errors import NotFoundError
from clipforge.db.models import AssetKind, Clip, Project
from clipforge.engines.errors import EngineError
from clipforge.engines.media.pictures import Area, take_picture
from clipforge.engines.media.tools import Tools
from clipforge.engines.vision.types import Window
from clipforge.storage.files import Storage

# A second in, most people have begun to speak and look into the camera.
_INSIDE_MS = 1_000
_CLIP_WIDTH, _VIDEO_WIDTH = 270, 480


def picture_address(clip: Clip) -> str:
    """Contains a key that changes with the picture, so browsers may keep it for long."""
    time_ms, areas = _look(clip)
    key = hashlib.sha256(json.dumps([time_ms, areas]).encode()).hexdigest()[:12]
    return f"/api/v1/clips/{clip.id}/picture?key={key}"


def _look(clip: Clip) -> tuple[int, list[Area]]:
    start = (clip.draft.choices if clip.draft else {}).get("start_ms")
    time_ms = (clip.start_ms if start is None else int(start)) + _INSIDE_MS
    part = next((p for p in clip.crop_parts if p.start_ms <= time_ms < p.end_ms), None)
    areas: list[Area] = []
    for window in map(Window.model_validate, part.windows if part else []):
        x, y = window.at(time_ms)
        areas.append((x, y, window.width, window.height))
    return time_ms, areas


def draw_clip(session: Session, settings: Settings, clip: Clip) -> bytes:
    time_ms, areas = _look(clip)
    return _draw(session, settings, clip.project, time_ms, areas)


def draw_moment(session: Session, settings: Settings, project_id: uuid.UUID, time_ms: int) -> bytes:
    project = session.get(Project, project_id)
    if project is None:
        raise NotFoundError("This project does not exist.")
    return _draw(session, settings, project, time_ms, [])


def _draw(
    session: Session, settings: Settings, project: Project, time_ms: int, areas: list[Area]
) -> bytes:
    preview = next((a for a in project.assets if a.kind == AssetKind.PREVIEW), None)
    storage = Storage(settings.data_dir)
    if preview is None or not storage.exists(preview.path):
        raise NotFoundError("The preview of this video is missing.")
    path = storage.absolute(preview.path)
    # Nobody else should wait for this connection while FFmpeg works.
    session.rollback()
    width = _CLIP_WIDTH if areas else _VIDEO_WIDTH
    try:
        return take_picture(Tools.from_settings(settings), path, time_ms, width=width, areas=areas)
    except EngineError as error:
        raise NotFoundError(error.message) from error
