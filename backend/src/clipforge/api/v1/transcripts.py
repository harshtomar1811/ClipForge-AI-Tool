"""Transcripts: make, read, correct and export them."""

import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query, Response

from clipforge.api.deps import SessionDep, SettingsDep
from clipforge.core.errors import NotFoundError
from clipforge.db.models import Speaker
from clipforge.jobs.dispatch import dispatch_all
from clipforge.schemas.project import ProjectDetail
from clipforge.schemas.transcript import (
    SegmentChanged,
    SegmentUpdate,
    SpeakerRead,
    SpeakerUpdate,
    StarRequest,
    StarsChanged,
    TranscriptRead,
    TranscriptRequest,
)
from clipforge.services import highlights as highlight_service
from clipforge.services import projects as project_service
from clipforge.services import transcripts as transcript_service
from clipforge.services.subtitles import ExportFormat, export_transcript
from clipforge.services.views import (
    read_accuracy,
    read_project_detail,
    read_segment,
    read_speaker,
    read_transcript,
)

router = APIRouter(tags=["transcripts"])

CONTENT_TYPES = {
    ExportFormat.TXT: "text/plain; charset=utf-8",
    ExportFormat.JSON: "application/json",
    ExportFormat.SRT: "application/x-subrip; charset=utf-8",
    ExportFormat.VTT: "text/vtt; charset=utf-8",
}


@router.post(
    "/projects/{project_id}/transcribe",
    status_code=HTTPStatus.ACCEPTED,
    summary="Make the transcript, or make it again in another language",
)
def transcribe_project(
    project_id: uuid.UUID, request: TranscriptRequest, session: SessionDep, settings: SettingsDep
) -> ProjectDetail:
    """Work that is already done is not repeated. Older versions stay available."""
    dispatch_all(
        project_service.request_transcript(
            session,
            settings,
            project_id,
            language=request.language,
            speaker_count=request.speaker_count,
        )
    )
    return read_project_detail(settings, *project_service.get_project(session, project_id))


@router.get("/projects/{project_id}/transcript", summary="Read a transcript")
def get_transcript(
    project_id: uuid.UUID,
    session: SessionDep,
    version: Annotated[int | None, Query(ge=1, description="Empty: the newest.")] = None,
) -> TranscriptRead:
    transcript = transcript_service.get_transcript(session, project_id, version)
    return read_transcript(transcript, transcript_service.list_versions(session, project_id))


@router.get(
    "/projects/{project_id}/transcript/export",
    summary="Download a transcript",
    response_class=Response,
    responses={200: {"content": {kind: {} for kind in CONTENT_TYPES.values()}}},
)
def export(
    project_id: uuid.UUID,
    session: SessionDep,
    kind: Annotated[ExportFormat, Query(alias="format")],
    version: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    transcript = transcript_service.get_transcript(session, project_id, version)
    name = project_service.safe_file_name(transcript.project.title)
    return Response(
        export_transcript(transcript, kind),
        media_type=CONTENT_TYPES[kind],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}.{kind}"},
    )


@router.patch("/transcript/segments/{segment_id}", summary="Correct a sentence")
def update_segment(
    segment_id: uuid.UUID, change: SegmentUpdate, session: SessionDep
) -> SegmentChanged:
    segment = transcript_service.get_segment(session, segment_id)
    if change.speaker_id is not None:
        speaker = session.get(Speaker, change.speaker_id)
        if speaker is None or speaker.transcript_id != segment.transcript_id:
            raise NotFoundError("This speaker does not belong to the transcript.")
        segment.speaker_id = speaker.id
    if change.text is not None:
        transcript_service.correct_segment(session, segment, change.text)
    if change.is_checked is not None:
        segment.is_checked = change.is_checked
    session.commit()
    return SegmentChanged(segment=read_segment(segment), accuracy=read_accuracy(segment.transcript))


@router.post("/transcript/segments/{segment_id}/star", summary="Mark a moment you would publish")
def star_segments(segment_id: uuid.UUID, request: StarRequest, session: SessionDep) -> StarsChanged:
    segment = transcript_service.get_segment(session, segment_id)
    changed = highlight_service.star_sentences(
        session, segment, request.through, is_starred=request.is_starred
    )
    return StarsChanged(is_starred=request.is_starred, segment_ids=[s.id for s in changed])


@router.patch("/speakers/{speaker_id}", summary="Give a speaker a name")
def update_speaker(
    speaker_id: uuid.UUID, change: SpeakerUpdate, session: SessionDep
) -> SpeakerRead:
    speaker = session.get(Speaker, speaker_id)
    if speaker is None:
        raise NotFoundError("This speaker does not exist.")
    speaker.name = change.name or None
    session.commit()
    return read_speaker(speaker)
