"""Finished clips: what you decided, and the files that were made."""

import uuid
from datetime import datetime
from fractions import Fraction
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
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
from clipforge.engines.render.types import Quality

if TYPE_CHECKING:
    from clipforge.db.models.highlight import Clip
    from clipforge.db.models.job import Job


class ClipDraft(Base):
    """What you are changing right now. The page saves it by itself, again and again.

    It becomes a version when you export the clip, or when you ask for one.
    """

    __tablename__ = "clip_drafts"

    clip_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clips.id", ondelete="CASCADE"), primary_key=True
    )
    choices: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Counts every save. A page that knows an older number has missed something.
    revision: Mapped[int] = mapped_column(Integer, default=1)
    # Which open page saved it last.
    editor: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    clip: Mapped["Clip"] = relationship(back_populates="draft")


class ClipVersion(Base):
    """One state of a clip. It never changes, so an old version can be made again exactly."""

    __tablename__ = "clip_versions"
    __table_args__ = (UniqueConstraint("clip_id", "number"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    # What you chose on the page.
    choices: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Everything that followed from it: cuts, words, windows and the caption style.
    plan: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    clip: Mapped["Clip"] = relationship(back_populates="versions")


class CaptionTemplate(Base):
    """A caption style of your own. The built-in ones are part of the program."""

    __tablename__ = "caption_templates"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(60))
    style: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now, onupdate=utc_now)


class Render(Base):
    """One export of a version. Its state is the state of its job."""

    __tablename__ = "renders"
    __table_args__ = (
        one_of("quality", Quality),
        Index("ix_renders_clip_id", "clip_id"),
        Index("ix_renders_version_id", "version_id"),
        Index("ix_renders_job_id", "job_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"))
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clip_versions.id", ondelete="CASCADE")
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), default=None
    )
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    frame_rate_num: Mapped[int] = mapped_column(Integer)
    frame_rate_den: Mapped[int] = mapped_column(Integer)
    quality: Mapped[str] = mapped_column(String(8))
    # Empty until the file is finished and checked.
    path: Mapped[str | None] = mapped_column(Text, default=None)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, default=None)
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    # The encoder, the time it took, the loudness, and notes.
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)

    clip: Mapped["Clip"] = relationship(back_populates="renders")
    version: Mapped[ClipVersion] = relationship()
    job: Mapped["Job | None"] = relationship()

    @property
    def frame_rate(self) -> Fraction:
        return Fraction(self.frame_rate_num, self.frame_rate_den)
