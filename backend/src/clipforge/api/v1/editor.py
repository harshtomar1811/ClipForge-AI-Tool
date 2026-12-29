"""The clip editor: words and waves, drafts, versions, fonts and small pictures."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from fastapi.responses import FileResponse

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.schemas.editor import CaptionOptions, RecentClip, TimelineRead
from clipforge.schemas.export import DraftSave, DraftSaved, VersionDetail
from clipforge.services import clip_pictures, editing, editor
from clipforge.services.export_views import read_version_detail

router = APIRouter(tags=["editor"])

# The address of a picture or a font contains everything that could change it.
_KEEP = {"Cache-Control": "private, max-age=604800"}
_JPEG: dict[int | str, dict[str, Any]] = {200: {"content": {"image/jpeg": {}}}}


@router.get("/clips", summary="List the clips you worked on last")
def list_recent(
    session: SessionDep, settings: SettingsDep, limit: Annotated[int, Query(ge=1, le=50)] = 6
) -> list[RecentClip]:
    return editor.list_recent(session, settings, limit)


@router.get("/clips/{clip_id}/timeline", summary="Read words, waves and camera cuts")
def get_timeline(
    clip_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    around_seconds: Annotated[
        int, Query(ge=0, le=180, description="How much is shown before and after the clip.")
    ] = 15,
) -> TimelineRead:
    clip = editing.get_clip(session, clip_id)
    return editor.read_timeline(session, settings, clip, around_seconds * 1000)


@router.put("/clips/{clip_id}/draft", summary="Save what you are changing")
def save_draft(
    clip_id: uuid.UUID, request: DraftSave, session: SessionDep, settings: SettingsDep
) -> DraftSaved:
    """Answers 409 if another page has saved in the meantime. Nothing is overwritten then."""
    draft = editing.save_draft(
        session,
        settings,
        editing.get_clip(session, clip_id),
        request.choices,
        revision=request.revision,
        editor=request.editor,
        parts=request.parts,
    )
    return DraftSaved(revision=draft.revision, saved_at=draft.updated_at)


@router.get("/clips/{clip_id}/versions/{number}", summary="Read the choices of an old version")
def get_version(clip_id: uuid.UUID, number: int, session: SessionDep) -> VersionDetail:
    clip = editing.get_clip(session, clip_id)
    return read_version_detail(session, clip, editing.get_version(clip, number))


@router.get(
    "/clips/{clip_id}/picture",
    summary="A small vertical picture of a clip",
    response_class=Response,
    responses=_JPEG,
)
def get_clip_picture(clip_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> Response:
    clip = editing.get_clip(session, clip_id)
    data = clip_pictures.draw_clip(session, settings, clip)
    return Response(data, media_type="image/jpeg", headers=_KEEP)


@router.get(
    "/projects/{project_id}/picture",
    summary="A small picture of one moment",
    response_class=Response,
    responses=_JPEG,
)
def get_project_picture(
    project_id: uuid.UUID,
    time_ms: Annotated[int, Query(ge=0)],
    session: SessionDep,
    settings: SettingsDep,
) -> Response:
    data = clip_pictures.draw_moment(session, settings, project_id, time_ms)
    return Response(data, media_type="image/jpeg", headers=_KEEP)


@router.get("/caption-options", summary="Fonts, colours and limits for captions")
def get_caption_options() -> CaptionOptions:
    return editor.read_caption_options()


@router.get(
    "/fonts/{name}", summary="A font, exactly as exports use it", response_class=FileResponse
)
def get_font(name: str) -> FileResponse:
    return FileResponse(editor.find_font(name), media_type="font/ttf", headers=_KEEP)
