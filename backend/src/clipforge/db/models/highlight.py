"""Suggested clips, and the ones you accepted."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clipforge.db.base import Base, one_of
from clipforge.db.types import UtcDateTime, utc_now

if TYPE_CHECKING:
    from clipforge.db.models.editing import ClipDraft, ClipVersion, Render
    from clipforge.db.models.framing import ClipFraming, CropPart
    from clipforge.db.models.project import Project
    from clipforge.db.models.transcript import Transcript


class CandidateStatus(StrEnum):
    SUGGESTED = "suggested"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class HighlightRun(Base):
    """One search for clips, with everything that explains its result later."""

    __tablename__ = "highlight_runs"
    __table_args__ = (
        Index("ix_highlight_runs_project_id", "project_id"),
        Index("ix_highlight_runs_transcript_id", "transcript_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transcripts.id", ondelete="CASCADE")
    )
    min_ms: Mapped[int] = mapped_column(Integer)
    max_ms: Mapped[int] = mapped_column(Integer)
    wanted: Mapped[int] = mapped_column(Integer)
    topic: Mapped[str] = mapped_column(String(200), default="")
    weights: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Empty when only measured signals were used.
    prompt_version: Mapped[str | None] = mapped_column(String(16), default=None)
    # What the language model says the video is about.
    summary: Mapped[str] = mapped_column(Text, default="")
    # How many clips were possible before the short list.
    possible: Mapped[int] = mapped_column(Integer)
    # The model, the device, the time and the graphics memory.
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    project: Mapped["Project"] = relationship(back_populates="highlight_runs")
    transcript: Mapped["Transcript"] = relationship()
    candidates: Mapped[list["ClipCandidate"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ClipCandidate.position",
    )


class ClipCandidate(Base):
    """A possible clip from the short list. Only the ones with a rank are suggested."""

    __tablename__ = "clip_candidates"
    __table_args__ = (one_of("status", CandidateStatus), UniqueConstraint("run_id", "position"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("highlight_runs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    # The measured signals and the answers of the model. Together with the weights
    # they give the score, so new weights never need the model.
    measured: Mapped[dict[str, Any]] = mapped_column(default=dict)
    ratings: Mapped[dict[str, Any]] = mapped_column(default=dict)
    headlines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # Positions of candidates that say nearly the same.
    twins: Mapped[list[int]] = mapped_column(JSON, default=list)
    total: Mapped[float] = mapped_column(Float)
    # 1 is the best. Empty: not suggested with these weights.
    rank: Mapped[int | None] = mapped_column(Integer, default=None)
    status: Mapped[str] = mapped_column(String(16), default=CandidateStatus.SUGGESTED)

    run: Mapped[HighlightRun] = relationship(back_populates="candidates")


class Clip(Base):
    """A clip you accepted: its vertical frame, your edits, and the finished files."""

    __tablename__ = "clips"
    __table_args__ = (
        Index("ix_clips_project_id", "project_id"),
        # One suggestion becomes at most one clip.
        UniqueConstraint("candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("clip_candidates.id", ondelete="SET NULL"), default=None
    )
    title: Mapped[str] = mapped_column(String(200))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    project: Mapped["Project"] = relationship(back_populates="clips")
    candidate: Mapped[ClipCandidate | None] = relationship()
    framing: Mapped["ClipFraming | None"] = relationship(
        back_populates="clip", cascade="all, delete-orphan", passive_deletes=True
    )
    crop_parts: Mapped[list["CropPart"]] = relationship(
        back_populates="clip",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CropPart.start_ms",
    )
    draft: Mapped["ClipDraft | None"] = relationship(
        back_populates="clip", cascade="all, delete-orphan", passive_deletes=True
    )
    versions: Mapped[list["ClipVersion"]] = relationship(
        back_populates="clip",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ClipVersion.number",
    )
    renders: Mapped[list["Render"]] = relationship(
        back_populates="clip",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Render.created_at.desc()",
    )
