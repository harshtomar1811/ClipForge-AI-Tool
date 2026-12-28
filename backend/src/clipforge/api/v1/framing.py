"""The vertical frame of a clip: make it, read it, and change it."""

import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.jobs.dispatch import dispatch_all
from clipforge.schemas.framing import CheckRequest, CropRead, CutRequest, PartChange
from clipforge.schemas.project import ProjectDetail
from clipforge.services import framing as framing_service
from clipforge.services import projects as project_service
from clipforge.services.framing_views import read_crop
from clipforge.services.views import read_project_detail

router = APIRouter(tags=["framing"])


@router.post("/clips/{clip_id}/reframe", status_code=HTTPStatus.ACCEPTED, summary="Frame one clip")
def reframe(clip_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> ProjectDetail:
    """Tracks the faces and plans the windows. Parts that you changed or checked stay."""
    clip = framing_service.get_clip(session, clip_id)
    project_id = clip.project_id
    dispatch_all([framing_service.request_framing(session, settings, clip)])
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.post(
    "/projects/{project_id}/reframe",
    status_code=HTTPStatus.ACCEPTED,
    summary="Frame all clips that have no frame yet",
)
def reframe_all(project_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> ProjectDetail:
    project_service.get_project(session, project_id)
    dispatch_all(framing_service.request_all(session, settings, project_id))
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.get("/clips/{clip_id}/crop", summary="Read the vertical frame of a clip")
def get_crop(clip_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> CropRead:
    return read_crop(session, settings, clip_id)


@router.put("/clips/{clip_id}/crop", summary="Choose the layout of one part yourself")
def put_crop(
    clip_id: uuid.UUID, change: PartChange, session: SessionDep, settings: SettingsDep
) -> CropRead:
    """Your choice is never replaced by a later automatic run."""
    part = framing_service.get_part(session, change.part_id, clip_id)
    place = None if change.x is None or change.y is None else (change.x, change.y)
    framing_service.change_part(session, settings, part, change.layout, change.people, place)
    return read_crop(session, settings, clip_id)


@router.post("/crop-parts/{part_id}/cut", summary="Make two parts out of one")
def cut_part(
    part_id: uuid.UUID, request: CutRequest, session: SessionDep, settings: SettingsDep
) -> CropRead:
    part = framing_service.get_part(session, part_id)
    framing_service.cut_part(session, part, request.time_ms)
    return read_crop(session, settings, part.clip_id)


@router.post("/crop-parts/{part_id}/check", summary="Mark a part as right")
def check_part(
    part_id: uuid.UUID, request: CheckRequest, session: SessionDep, settings: SettingsDep
) -> CropRead:
    """Checked parts are protected, and `evaluate-framing` counts them."""
    part = framing_service.get_part(session, part_id)
    framing_service.check_part(session, part, is_checked=request.is_checked)
    return read_crop(session, settings, part.clip_id)


@router.post("/crop-parts/{part_id}/reset", summary="Go back to the automatic choice")
def reset_part(part_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> CropRead:
    """For the whole shot around this part."""
    part = framing_service.get_part(session, part_id)
    clip_id = part.clip_id
    framing_service.reset_shot(session, settings, part)
    return read_crop(session, settings, clip_id)


@router.post(
    "/clips/{clip_id}/check-video",
    status_code=HTTPStatus.ACCEPTED,
    summary="Draw what ClipForge saw and decided",
)
def make_check_video(
    clip_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> ProjectDetail:
    project_id = framing_service.get_clip(session, clip_id).project_id
    dispatch_all([framing_service.request_check_video(session, settings, clip_id)])
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.get(
    "/clips/{clip_id}/check-video/file",
    summary="Play or download the check video",
    response_class=FileResponse,
)
def read_check_video(
    clip_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    download: Annotated[bool, Query(description="Save the file instead of playing it.")] = False,
) -> FileResponse:
    clip, path = framing_service.find_check_video(session, settings, clip_id)
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"{clip.title} (check).mp4" if download else None,
        content_disposition_type="attachment" if download else "inline",
        # The same address shows a new video after the next run.
        headers={"Cache-Control": "no-cache"},
    )
