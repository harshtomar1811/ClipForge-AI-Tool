"""Camera cuts of a video, and the vertical frame of each clip."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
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
from clipforge.engines.vision.types import Layout, Reason

if TYPE_CHECKING:
    from clipforge.db.models.highlight import Clip
    from clipforge.db.models.transcript import Speaker


class Shot(Base):
    """A run of pictures from one camera, without a cut."""

    __tablename__ = "shots"
    __table_args__ = (UniqueConstraint("project_id", "position"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    # How clear the cut at the beginning is. The first shot has none.
    score: Mapped[float] = mapped_column(Float, default=0.0)


class ClipFraming(Base):
    """What ClipForge saw in a clip. Making it again replaces this row."""

    __tablename__ = "clip_framings"
    __table_args__ = (UniqueConstraint("clip_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"))
    # The place of every face in every picture. Too many rows for a database.
    path: Mapped[str] = mapped_column(Text)
    # The size of the video, for the shape of the windows.
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    people: Mapped[int] = mapped_column(Integer)
    # The model, the device, the time and the graphics memory.
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    clip: Mapped["Clip"] = relationship(back_populates="framing")
    tracks: Mapped[list["FaceTrack"]] = relationship(
        back_populates="framing",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="FaceTrack.position",
    )


class FaceTrack(Base):
    """One face in one shot."""

    __tablename__ = "face_tracks"
    __table_args__ = (
        UniqueConstraint("framing_id", "position"),
        Index("ix_face_tracks_speaker_id", "speaker_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    framing_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clip_framings.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    # The number of the shot inside the clip.
    shot: Mapped[int] = mapped_column(Integer)
    # The same number means the same person, as far as ClipForge can tell.
    person: Mapped[int] = mapped_column(Integer)
    # The voice of the transcript that belongs to this face. Empty: unclear.
    speaker_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("speakers.id", ondelete="SET NULL"), default=None
    )
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    # How much of this time the face was speaking, from 0 to 1.
    talking: Mapped[float] = mapped_column(Float)

    framing: Mapped[ClipFraming] = relationship(back_populates="tracks")
    speaker: Mapped["Speaker | None"] = relationship()


class CropPart(Base):
    """A piece of a clip with one layout, and the way of its windows.

    Belongs to the clip and not to the framing: a part that you changed or checked stays
    when the faces are searched again.
    """

    __tablename__ = "crop_parts"
    __table_args__ = (
        one_of("layout", Layout),
        one_of("reason", Reason),
        Index("ix_crop_parts_clip_id", "clip_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    layout: Mapped[str] = mapped_column(String(16))
    people: Mapped[list[int]] = mapped_column(JSON, default=list)
    windows: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    # You chose this layout.
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    # You looked at it, and it is right.
    is_checked: Mapped[bool] = mapped_column(Boolean, default=False)

    clip: Mapped["Clip"] = relationship(back_populates="crop_parts")

    @property
    def is_protected(self) -> bool:
        return self.is_manual or self.is_checked
