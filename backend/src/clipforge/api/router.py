"""All endpoints of version 1."""

from fastapi import APIRouter

from clipforge.api.v1 import (
    accounts,
    editor,
    exports,
    framing,
    highlights,
    jobs,
    media,
    posts,
    projects,
    system,
    transcripts,
)
from clipforge.schemas.error import ErrorBody

# Documents the shared error shape for every endpoint.
router = APIRouter(
    prefix="/api/v1",
    responses={"4XX": {"model": ErrorBody}, "5XX": {"model": ErrorBody}},
)
router.include_router(system.router)
router.include_router(projects.router)
router.include_router(transcripts.router)
router.include_router(highlights.router)
router.include_router(framing.router)
router.include_router(editor.router)
router.include_router(exports.router)
router.include_router(accounts.router)
router.include_router(posts.router)
router.include_router(jobs.router)
router.include_router(media.router)
