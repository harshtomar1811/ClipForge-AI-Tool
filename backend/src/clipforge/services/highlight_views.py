"""Turns suggested clips into the shapes of the API."""

from sqlalchemy.orm import Session

from clipforge.core.config import Settings
from clipforge.db.models import CandidateStatus, Clip, ClipCandidate, HighlightRun
from clipforge.engines.highlights.score import Weights, combine
from clipforge.engines.highlights.types import Criterion
from clipforge.engines.llm.ollama import Ollama
from clipforge.engines.speech.models import TOPIC_MODEL, ModelStore
from clipforge.engines.speech.types import RunReport
from clipforge.schemas.highlight import (
    CandidateRead,
    ClipRead,
    CriterionRead,
    HighlightOptions,
    HighlightsRead,
    RunRead,
    RunSummary,
    ScoreRead,
)
from clipforge.services import highlights
from clipforge.services.clip_pictures import picture_address
from clipforge.services.framing_views import needs_check
from clipforge.services.transcripts import list_versions

# Shown on the page, so every score can be understood.
CRITERIA = {
    Criterion.HOOK: ("Hook", "Would the first seconds make someone stay?"),
    Criterion.COMPLETENESS: ("Complete", "Is there a beginning, a point and an end?"),
    Criterion.INFORMATION: ("Information", "Does the viewer learn something specific?"),
    Criterion.STANDALONE: ("Stands alone", "Does it make sense without the full video?"),
    Criterion.EMOTION: ("Emotion", "Is there surprise, humour, tension or conviction?"),
    Criterion.ENDING: ("Ending", "Does it finish cleanly?"),
    Criterion.CLARITY: ("Clarity", "Can the words be understood?"),
    Criterion.RELEVANCE: ("Topic", "Does it fit the topic you asked for?"),
}


def read_options(settings: Settings) -> HighlightOptions:
    state = Ollama(settings.ollama_url, settings.language_model).look()
    weights = highlights.current_weights()
    return HighlightOptions(
        model=settings.language_model,
        model_is_ready=state.is_ready,
        problem=state.problem or state.warning,
        fix=state.fix,
        can_compare_meaning=ModelStore(settings.model_dir).is_installed(TOPIC_MODEL.name),
        criteria=[
            CriterionRead(id=c, label=label, question=question, weight=weights.of(c))
            for c, (label, question) in CRITERIA.items()
        ],
    )


def read_candidate(row: ClipCandidate) -> CandidateRead:
    clip = highlights.read_candidate(row)
    scores = combine(clip.measured, clip.ratings)
    return CandidateRead(
        id=row.id,
        rank=row.rank,
        start_ms=row.start_ms,
        end_ms=row.end_ms,
        total=row.total,
        is_judged=clip.is_judged,
        text=row.text,
        reason=row.reason,
        scores=[
            ScoreRead(criterion=c, score=scores[c], rating=clip.ratings.get(c)) for c in Criterion
        ],
        headlines=clip.headlines,
        status=CandidateStatus(row.status),
    )


def read_highlights(session: Session, run: HighlightRun) -> HighlightsRead:
    """The suggestions in their order. A clip you decided about stays visible, also when
    other weights would no longer suggest it."""
    shown = [
        row
        for row in run.candidates
        if row.rank is not None or row.status != CandidateStatus.SUGGESTED
    ]
    versions = list_versions(session, run.project_id)
    return HighlightsRead(
        run=RunRead(
            id=run.id,
            created_at=run.created_at,
            min_ms=run.min_ms,
            max_ms=run.max_ms,
            wanted=run.wanted,
            topic=run.topic,
            weights=Weights.model_validate(run.weights),
            measured_only=run.prompt_version is None,
            summary=run.summary,
            possible=run.possible,
            compared=len(run.candidates),
            report=RunReport.model_validate(run.report),
            transcript_version=run.transcript.version,
            is_outdated=max(versions) > run.transcript.version,
        ),
        runs=[
            RunSummary(id=other.id, created_at=other.created_at)
            for other in highlights.list_runs(session, run.project_id)
        ],
        candidates=[
            read_candidate(row)
            for row in sorted(shown, key=lambda r: (r.rank is None, r.rank or 0, -r.total))
        ],
    )


def read_clip(clip: Clip) -> ClipRead:
    edited = {"start_ms": clip.start_ms, "end_ms": clip.end_ms}
    if clip.draft is not None:
        edited |= {k: clip.draft.choices[k] for k in edited if clip.draft.choices[k] is not None}
    return ClipRead(
        id=clip.id,
        candidate_id=clip.candidate_id,
        title=clip.title,
        start_ms=edited["start_ms"],
        end_ms=edited["end_ms"],
        created_at=clip.created_at,
        changed_at=clip.draft.updated_at if clip.draft else clip.created_at,
        is_edited=clip.draft is not None or bool(clip.versions),
        picture=picture_address(clip),
        is_framed=clip.framing is not None,
        parts_to_check=sum(needs_check(part) for part in clip.crop_parts),
    )
