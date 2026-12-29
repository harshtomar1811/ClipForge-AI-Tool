"""Projects: add a video, look at it, rename it, delete it."""

import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.core.errors import AppError
from clipforge.engines.errors import EngineError
from clipforge.engines.highlights.types import Wish
from clipforge.engines.media.youtube import find_video_id
from clipforge.jobs.dispatch import dispatch_all
from clipforge.schemas.highlight import HighlightRequest
from clipforge.schemas.project import (
    LinkImport,
    ProjectDetail,
    ProjectList,
    ProjectStatus,
    ProjectSummary,
    ProjectUpdate,
    SourceOptions,
)
from clipforge.schemas.transcript import LanguageChoice
from clipforge.services import projects as project_service
from clipforge.services import uploads
from clipforge.services.views import read_project, read_project_detail

router = APIRouter(prefix="/projects", tags=["projects"])


class LinksDisabledError(AppError):
    status = HTTPStatus.FORBIDDEN
    code = "links_disabled"


@router.get("/source-options", summary="Which videos can be added")
def read_source_options(settings: SettingsDep) -> SourceOptions:
    return SourceOptions(
        max_upload_bytes=settings.max_upload_bytes,
        available_bytes=uploads.available_bytes(settings),
        extensions=list(uploads.EXTENSIONS),
        youtube_links_enabled=settings.youtube_links_enabled,
        speech=project_service.speech_options(settings),
    )


@router.get("/summary", summary="Totals for the dashboard")
def read_summary(session: SessionDep, settings: SettingsDep) -> ProjectSummary:
    summary = project_service.summarise(session)
    return ProjectSummary(
        projects=summary.projects,
        processing=summary.processing,
        video_ms=summary.video_ms,
        clips=summary.clips,
        exports=summary.exports,
        used_bytes=summary.used_bytes,
        quota_bytes=settings.storage_quota_gb * 1024**3,
    )


@router.post(
    "/upload",
    status_code=HTTPStatus.CREATED,
    summary="Add a video file",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_project(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    file_name: Annotated[str, Query(min_length=1, max_length=500)],
    title: Annotated[str, Query(max_length=200)] = "",
    allow_duplicate: bool = False,
    language: LanguageChoice = "auto",
    speaker_count: Annotated[int | None, Query(ge=1, le=20)] = None,
    find_clips: Annotated[
        str, Query(max_length=1000, description="A wish for clips as JSON. Empty: none.")
    ] = "",
) -> ProjectDetail:
    """The request body is the file itself, without a form around it."""
    wish = _read_wish(find_clips)
    length = request.headers.get("content-length", "")
    uploads.check_before_upload(settings, file_name, int(length) if length.isdecimal() else None)
    try:
        upload = await uploads.receive(settings, request.stream())
    except ClientDisconnect:
        # Nobody is left to read an answer. The unfinished file is already gone.
        raise AppError("The upload was interrupted.") from None

    def create() -> ProjectDetail:
        try:
            project, jobs = project_service.create_from_upload(
                session,
                settings,
                upload=upload.path,
                file_name=file_name,
                title=title,
                facts=upload.facts,
                sha256=upload.sha256,
                allow_duplicate=allow_duplicate,
                language=language,
                speaker_count=speaker_count,
                find_clips=wish,
            )
        finally:
            upload.path.unlink(missing_ok=True)
        dispatch_all(jobs)
        return read_project_detail(settings, *project_service.get_project(session, project.id))

    return await run_in_threadpool(create)


def _read_wish(text: str) -> Wish | None:
    if not text:
        return None
    try:
        return HighlightRequest.model_validate_json(text).as_wish()
    except ValidationError as error:
        raise AppError("The wish for clips cannot be read.") from error


@router.post(
    "/import-link", status_code=HTTPStatus.ACCEPTED, summary="Add a video from a YouTube link"
)
def import_link(request: LinkImport, session: SessionDep, settings: SettingsDep) -> ProjectDetail:
    if not settings.youtube_links_enabled:
        raise LinksDisabledError(
            "Links are switched off. Set CLIPFORGE_YOUTUBE_LINKS_ENABLED=true in .env to use them."
        )
    try:
        video_id = find_video_id(request.url)
    except EngineError as error:
        raise uploads.UnusableVideoError(error.code, error.message) from error
    uploads.check_disk_space(settings)
    project, jobs = project_service.create_from_link(
        session,
        settings,
        video_id=video_id,
        title=request.title,
        max_height=request.max_height,
        allow_duplicate=request.allow_duplicate,
        language=request.language,
        speaker_count=request.speaker_count,
        find_clips=request.find_clips.as_wish() if request.find_clips else None,
    )
    dispatch_all(jobs)
    return read_project_detail(settings, *project_service.get_project(session, project.id))


@router.get("", summary="List projects, newest first")
def list_projects(
    session: SessionDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    search: Annotated[str, Query(max_length=200)] = "",
    status: ProjectStatus | None = None,
) -> ProjectList:
    rows, total = project_service.list_projects(
        session, limit=limit, offset=offset, search=search, status=status
    )
    return ProjectList(items=[read_project(settings, *row) for row in rows], total=total)


@router.get("/{project_id}", summary="Read one project with its files and steps")
def get_project(project_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> ProjectDetail:
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.patch("/{project_id}", summary="Rename a project")
def update_project(
    project_id: uuid.UUID, change: ProjectUpdate, session: SessionDep, settings: SettingsDep
) -> ProjectDetail:
    project_service.rename_project(session, project_id, change.title)
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.delete(
    "/{project_id}", status_code=HTTPStatus.NO_CONTENT, summary="Delete a project and its files"
)
def delete_project(project_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> Response:
    project_service.delete_project(session, settings, project_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post(
    "/{project_id}/prepare",
    status_code=HTTPStatus.ACCEPTED,
    summary="Repeat failed, cancelled and missing steps",
)
def prepare_project(
    project_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> ProjectDetail:
    """Finished steps are skipped, so this is safe to call at any time."""
    dispatch_all(project_service.prepare_again(session, settings, project_id))
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.post("/{project_id}/cancel", summary="Stop preparing a project")
def cancel_project(
    project_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> ProjectDetail:
    project_service.cancel_project(session, project_id)
    return read_project_detail(settings, *project_service.get_project(session, project_id))
