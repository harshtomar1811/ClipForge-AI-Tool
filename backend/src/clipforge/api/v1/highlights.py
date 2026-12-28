"""Suggested clips: find, rank, accept and reject them."""

import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.db.models import CandidateStatus
from clipforge.engines.highlights.score import Weights
from clipforge.engines.highlights.types import Wish
from clipforge.jobs.dispatch import dispatch_all
from clipforge.schemas.highlight import (
    AcceptRequest,
    CandidateRead,
    ClipRead,
    HighlightOptions,
    HighlightRequest,
    HighlightsRead,
)
from clipforge.schemas.project import ProjectDetail
from clipforge.services import highlights as highlight_service
from clipforge.services import projects as project_service
from clipforge.services.highlight_views import (
    read_candidate,
    read_clip,
    read_highlights,
    read_options,
)
from clipforge.services.views import read_project_detail

router = APIRouter(tags=["highlights"])


@router.get("/highlights/options", summary="Is the language model ready?")
def get_options(settings: SettingsDep) -> HighlightOptions:
    return read_options(settings)


@router.post(
    "/projects/{project_id}/highlights",
    status_code=HTTPStatus.ACCEPTED,
    summary="Find the best moments",
)
def find_highlights(
    project_id: uuid.UUID, request: HighlightRequest, session: SessionDep, settings: SettingsDep
) -> ProjectDetail:
    """Older results and accepted clips stay. Without Ollama, only measured signals count."""
    wish = Wish(
        min_ms=request.min_seconds * 1000,
        max_ms=request.max_seconds * 1000,
        wanted=request.wanted,
        topic=request.topic,
    )
    dispatch_all([highlight_service.request_highlights(session, settings, project_id, wish)])
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.get("/projects/{project_id}/candidates", summary="Read the suggested clips")
def get_candidates(
    project_id: uuid.UUID,
    session: SessionDep,
    run_id: Annotated[uuid.UUID | None, Query(description="Empty: the newest search.")] = None,
) -> HighlightsRead:
    return read_highlights(session, highlight_service.get_run(session, project_id, run_id))


@router.patch("/highlights/{run_id}/weights", summary="Rank the suggestions in another way")
def change_weights(run_id: uuid.UUID, weights: Weights, session: SessionDep) -> HighlightsRead:
    """Calculates the scores again. The language model is not needed."""
    return read_highlights(session, highlight_service.change_weights(session, run_id, weights))


@router.post("/candidates/{candidate_id}/accept", summary="Turn a suggestion into a clip")
def accept(candidate_id: uuid.UUID, request: AcceptRequest, session: SessionDep) -> CandidateRead:
    return read_candidate(highlight_service.accept_candidate(session, candidate_id, request.title))


@router.post("/candidates/{candidate_id}/reject", summary="Hide a suggestion")
def reject(candidate_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> CandidateRead:
    return read_candidate(
        highlight_service.set_aside(session, settings, candidate_id, CandidateStatus.REJECTED)
    )


@router.post("/candidates/{candidate_id}/restore", summary="Undo accepting or rejecting")
def restore(candidate_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> CandidateRead:
    return read_candidate(
        highlight_service.set_aside(session, settings, candidate_id, CandidateStatus.SUGGESTED)
    )


@router.get("/projects/{project_id}/clips", summary="List the accepted clips")
def list_clips(project_id: uuid.UUID, session: SessionDep) -> list[ClipRead]:
    return [read_clip(clip) for clip in highlight_service.list_clips(session, project_id)]
