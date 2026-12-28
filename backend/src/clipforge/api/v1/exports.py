"""Finishing clips: your choices, caption styles, exact pictures and exports."""

import uuid
from fractions import Fraction
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query, Response
from fastapi.responses import FileResponse

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.core.errors import AppError
from clipforge.engines.edit.types import EditChoices
from clipforge.engines.render.types import FULL_HD, ULTRA_HD
from clipforge.jobs.dispatch import dispatch_all
from clipforge.schemas.export import (
    BatchAnswer,
    BatchProblem,
    BatchRequest,
    ClipEdit,
    PictureRequest,
    PlanRead,
    RenderRead,
    RenderRequest,
    RenderSettings,
    TemplateChange,
    TemplateCreate,
    TemplateRead,
)
from clipforge.services import editing
from clipforge.services import projects as project_service
from clipforge.services import renders as render_service
from clipforge.services.export_views import (
    read_clip_edit,
    read_render,
    read_template,
    read_templates,
    try_choices,
)

router = APIRouter(tags=["exports"])


# The edit


@router.get("/clips/{clip_id}", summary="Read your choices, the plan and the exports of a clip")
def get_clip(clip_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> ClipEdit:
    return read_clip_edit(session, settings, editing.get_clip(session, clip_id))


@router.post("/clips/{clip_id}/plan", summary="Try choices without saving them")
def try_plan(
    clip_id: uuid.UUID, choices: EditChoices, session: SessionDep, settings: SettingsDep
) -> PlanRead:
    """Which pieces would be cut out, and how long the clip would be."""
    return try_choices(session, settings, editing.get_clip(session, clip_id), choices)


@router.post(
    "/clips/{clip_id}/versions", status_code=HTTPStatus.CREATED, summary="Save your choices"
)
def save_version(
    clip_id: uuid.UUID, choices: EditChoices, session: SessionDep, settings: SettingsDep
) -> ClipEdit:
    """Makes a new version. Old ones never change. The same choices again change nothing."""
    clip = editing.get_clip(session, clip_id)
    editing.save_version(session, settings, clip, choices)
    return read_clip_edit(session, settings, clip)


@router.post(
    "/clips/{clip_id}/preview-frame",
    summary="Draw one exact picture of the finished clip",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
def draw_picture(
    clip_id: uuid.UUID, request: PictureRequest, session: SessionDep, settings: SettingsDep
) -> Response:
    """Made with the same settings as an export, so it looks exactly the same."""
    clip = editing.get_clip(session, clip_id)
    picture, time_ms = render_service.draw_picture(
        session, settings, clip, request.choices, request.time_ms
    )
    return Response(
        picture,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store", "X-Picture-Time-Ms": f"{time_ms:.1f}"},
    )


# Exports


def _wish(request: RenderSettings) -> render_service.Wish:
    return render_service.Wish(
        size=FULL_HD if request.height == FULL_HD.height else ULTRA_HD,
        quality=request.quality,
        rate=Fraction(30) if request.frame_rate == "30" else None,
    )


@router.post("/clips/{clip_id}/render", status_code=HTTPStatus.ACCEPTED, summary="Export a clip")
def render_clip(
    clip_id: uuid.UUID, request: RenderRequest, session: SessionDep, settings: SettingsDep
) -> RenderRead:
    """Uses the transcript and the vertical frame as they are now.

    If exactly this export exists already, you get it back and nothing is made twice.
    """
    clip = editing.get_clip(session, clip_id)
    if request.version is not None:
        version = editing.get_version(clip, request.version)
    else:
        choices = request.choices or editing.current_choices(session, clip)
        version = editing.save_version(session, settings, clip, choices)
    render, is_new = render_service.request_render(session, settings, clip, version, _wish(request))
    if is_new and render.job is not None:
        dispatch_all([render.job])
    session.refresh(render)
    return read_render(render)


@router.post("/renders/batch", status_code=HTTPStatus.ACCEPTED, summary="Export many clips")
def render_many(request: BatchRequest, session: SessionDep, settings: SettingsDep) -> BatchAnswer:
    """Each clip is a job of its own, so one that fails does not stop the others."""
    made, problems = [], []
    for clip_id in dict.fromkeys(request.clip_ids):
        try:
            clip = editing.get_clip(session, clip_id)
            version = editing.save_version(
                session, settings, clip, editing.current_choices(session, clip)
            )
            made.append(
                render_service.request_render(session, settings, clip, version, _wish(request))
            )
        except AppError as error:
            session.rollback()
            problems.append(BatchProblem(clip_id=clip_id, message=error.message))
    dispatch_all([render.job for render, is_new in made if is_new and render.job is not None])
    return BatchAnswer(renders=[read_render(render) for render, _ in made], problems=problems)


@router.get("/projects/{project_id}/renders", summary="List the exports of a project")
def list_renders(project_id: uuid.UUID, session: SessionDep) -> list[RenderRead]:
    project_service.get_project(session, project_id)
    return [read_render(render) for render in render_service.list_renders(session, project_id)]


@router.get("/renders/{render_id}", summary="Read one export")
def get_render(render_id: uuid.UUID, session: SessionDep) -> RenderRead:
    return read_render(render_service.get_render(session, render_id))


@router.get(
    "/renders/{render_id}/file",
    summary="Play or download a finished clip",
    response_class=FileResponse,
    responses={206: {"description": "A part of the file, as asked for by a player."}},
)
def read_export_file(
    render_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    download: Annotated[bool, Query(description="Save the file instead of playing it.")] = False,
) -> FileResponse:
    render, path = render_service.find_file(session, settings, render_id)
    name = project_service.plain_file_name(render.clip.title, "clip")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"{name}.mp4" if download else None,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.delete(
    "/renders/{render_id}", status_code=HTTPStatus.NO_CONTENT, summary="Delete an export"
)
def delete_render(render_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> None:
    """Also deletes the file. The clip and its versions stay, so you can export it again."""
    render_service.delete_render(session, settings, render_id)


# Caption styles


@router.get("/caption-templates", summary="List all caption styles")
def list_templates(session: SessionDep) -> list[TemplateRead]:
    return read_templates(session)


@router.post("/caption-templates", status_code=HTTPStatus.CREATED, summary="Add a caption style")
def create_template(request: TemplateCreate, session: SessionDep) -> TemplateRead:
    return read_template(editing.save_template(session, request.name, request.style))


@router.patch("/caption-templates/{template_id}", summary="Change a caption style")
def change_template(template_id: str, request: TemplateChange, session: SessionDep) -> TemplateRead:
    """Finished clips keep their look."""
    return read_template(editing.change_template(session, template_id, request.name, request.style))


@router.delete(
    "/caption-templates/{template_id}",
    status_code=HTTPStatus.NO_CONTENT,
    summary="Delete a caption style",
)
def delete_template(template_id: str, session: SessionDep) -> None:
    editing.delete_template(session, template_id)
