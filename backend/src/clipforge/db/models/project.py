"""A project: one source video and everything made from it."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clipforge.db.base import Base, one_of
from clipforge.db.types import UtcDateTime, utc_now

if TYPE_CHECKING:
    from clipforge.db.models.highlight import Clip, HighlightRun
    from clipforge.db.models.job import Job
    from clipforge.db.models.media_asset import MediaAsset
    from clipforge.db.models.transcript import Transcript


class SourceType(StrEnum):
    UPLOAD = "upload"
    YOUTUBE = "youtube"


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        one_of("source_type", SourceType),
        Index("ix_projects_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(16))
    # The original file name or the video address. Only shown, never opened.
    source_name: Mapped[str] = mapped_column(Text)
    # For links: the chosen quality.
    import_options: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # For links: when you confirmed that you may use the video.
    rights_confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    # "auto" or a language. None means: no transcript was asked for.
    language: Mapped[str | None] = mapped_column(String(16), default=None)
    # None means: find out.
    speaker_count: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now, onupdate=utc_now)

    # `passive_deletes` leaves the deleting to the database, which does it in one
    # step together with the project.
    assets: Mapped[list["MediaAsset"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    jobs: Mapped[list["Job"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Job.created_at",
    )
    transcripts: Mapped[list["Transcript"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Transcript.version",
    )
    highlight_runs: Mapped[list["HighlightRun"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="HighlightRun.created_at",
    )
    clips: Mapped[list["Clip"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Clip.start_ms",
    )
