"""Planning posts. ClipForge sends nothing that you did not approve."""

import uuid
from http import HTTPStatus
from urllib.parse import quote

from fastapi import APIRouter, Response

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.schemas.social import (
    ApproveRequest,
    FinishRequest,
    PostDetail,
    PostRead,
    PostSave,
)
from clipforge.services import posts as service
from clipforge.services.post_views import read_detail, read_post, write_text_file
from clipforge.services.projects import plain_file_name

router = APIRouter(prefix="/posts", tags=["publishing"])


@router.get("", summary="List all posts")
def list_posts(session: SessionDep, settings: SettingsDep) -> list[PostRead]:
    return [read_post(session, settings, post) for post in service.list_posts(session)]


@router.post("", status_code=HTTPStatus.CREATED, summary="Write a draft")
def create_post(request: PostSave, session: SessionDep, settings: SettingsDep) -> PostDetail:
    return read_detail(session, settings, service.create_post(session, request))


@router.get("/{post_id}", summary="Read a post and its history")
def get_post(post_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> PostDetail:
    return read_detail(session, settings, service.get_post(session, post_id))


@router.put("/{post_id}", summary="Change a post that is not approved")
def change_post(
    post_id: uuid.UUID, request: PostSave, session: SessionDep, settings: SettingsDep
) -> PostDetail:
    return read_detail(session, settings, service.change_post(session, post_id, request))


@router.delete("/{post_id}", status_code=HTTPStatus.NO_CONTENT, summary="Delete a post")
def delete_post(post_id: uuid.UUID, session: SessionDep) -> None:
    """Only in ClipForge. A published post stays on its platform."""
    service.delete_post(session, post_id)


@router.post("/{post_id}/approve", summary="Approve a post, for now or for later")
def approve_post(
    post_id: uuid.UUID, request: ApproveRequest, session: SessionDep, settings: SettingsDep
) -> PostDetail:
    post = service.approve_post(
        session,
        settings,
        post_id,
        content=request.content,
        moment=service.Moment(request.local_time, request.time_zone),
        rights_confirmed=request.rights_confirmed,
    )
    return read_detail(session, settings, post)


@router.post("/{post_id}/take-back", summary="Stop a planned post")
def take_back_post(post_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> PostDetail:
    """The post becomes a draft. Possible until the moment it begins."""
    return read_detail(session, settings, service.take_back(session, post_id))


@router.post("/{post_id}/finish", summary="Say what you did or saw yourself")
def finish_post(
    post_id: uuid.UUID, request: FinishRequest, session: SessionDep, settings: SettingsDep
) -> PostDetail:
    """For posts you upload yourself, and for posts where the platform gave no clear answer."""
    post = service.finish_by_hand(session, post_id, exists=request.exists, link=request.link)
    return read_detail(session, settings, post)


@router.get(
    "/{post_id}/text",
    summary="Download title and text",
    response_class=Response,
    responses={200: {"content": {"text/plain": {}}}},
)
def read_post_text(post_id: uuid.UUID, session: SessionDep) -> Response:
    post = service.get_post(session, post_id)
    name = plain_file_name(post.clip_title, "post")
    return Response(
        # The mark at the start helps Windows programs to read Hindi correctly.
        ("\ufeff" + write_text_file(post)).encode(),
        media_type="text/plain; charset=utf-8",
        # This form also allows names in Hindi.
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.txt"},
    )
