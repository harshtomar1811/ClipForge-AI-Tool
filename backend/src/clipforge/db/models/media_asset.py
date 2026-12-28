"""Files that belong to a project. The files are on disk, this table describes them."""

import uuid
from datetime import datetime
from enum import StrEnum
from fractions import Fraction
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clipforge.db.base import Base, one_of
from clipforge.db.types import UtcDateTime, utc_now

if TYPE_CHECKING:
    from clipforge.db.models.project import Project


class AssetKind(StrEnum):
    SOURCE = "source"
    # A copy with a steady frame rate, made only for videos that need it.
    STEADY = "steady"
    AUDIO = "audio"
    PREVIEW = "preview"
    THUMBNAIL = "thumbnail"
    # Data files: recognised words, speaker turns, and the finished transcript.
    WORDS = "words"
    SPEAKERS = "speakers"
    TRANSCRIPT = "transcript"
    # The camera cuts.
    SHOTS = "shots"


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (
        one_of("kind", AssetKind),
        # A project has at most one file of each kind.
        UniqueConstraint("project_id", "kind"),
        Index("ix_media_assets_sha256", "sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    # Relative to the data folder, so the whole folder can move to another disk.
    path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Only for the source. Finds a video that was already added.
    sha256: Mapped[str | None] = mapped_column(String(64), default=None)

    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    width: Mapped[int | None] = mapped_column(Integer, default=None)
    height: Mapped[int | None] = mapped_column(Integer, default=None)
    # Kept as a fraction. 29.97 is really 30000/1001, and rounding it would move
    # sound and picture apart by several seconds per hour.
    frame_rate_num: Mapped[int | None] = mapped_column(Integer, default=None)
    frame_rate_den: Mapped[int | None] = mapped_column(Integer, default=None)
    # Codecs, stream numbers and similar facts that nobody searches for.
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    project: Mapped["Project"] = relationship(back_populates="assets")

    @property
    def frame_rate(self) -> Fraction | None:
        if self.frame_rate_num is None or not self.frame_rate_den:
            return None
        return Fraction(self.frame_rate_num, self.frame_rate_den)
