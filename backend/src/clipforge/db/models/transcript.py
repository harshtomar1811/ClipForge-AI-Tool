"""Transcripts: who said what, and when."""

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
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clipforge.db.base import Base, one_of
from clipforge.db.types import UtcDateTime, utc_now
from clipforge.engines.speech.types import Filler, Language

if TYPE_CHECKING:
    from clipforge.db.models.project import Project


class Transcript(Base):
    """One version. Making the transcript again adds a version and changes no old one."""

    __tablename__ = "transcripts"
    __table_args__ = (one_of("language", Language), UniqueConstraint("project_id", "version"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(16))
    duration_ms: Mapped[int] = mapped_column(Integer)
    # Silences and speech without words, found by the voice detector.
    marks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # Which models ran, on which device, and how much memory they needed.
    runs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    project: Mapped["Project"] = relationship(back_populates="transcripts")
    speakers: Mapped[list["Speaker"]] = relationship(
        back_populates="transcript",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Speaker.position",
    )
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="transcript",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TranscriptSegment.position",
    )


class Speaker(Base):
    __tablename__ = "speakers"
    __table_args__ = (UniqueConstraint("transcript_id", "position"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transcripts.id", ondelete="CASCADE")
    )
    # 0 for the first voice in the video. Also decides the colour on the page.
    position: Mapped[int] = mapped_column(Integer)
    # The name you gave. Without one, the page shows "Speaker A".
    name: Mapped[str | None] = mapped_column(String(80), default=None)

    transcript: Mapped[Transcript] = relationship(back_populates="speakers")

    @property
    def label(self) -> str:
        return self.name or f"Speaker {chr(ord('A') + self.position % 26)}"


class TranscriptSegment(Base):
    """About one sentence."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("transcript_id", "position"),
        Index("ix_transcript_segments_speaker_id", "speaker_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transcripts.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    speaker_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("speakers.id", ondelete="SET NULL"), default=None
    )
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # What the model wrote. It never changes, so the accuracy can be measured.
    original_text: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    # You listened to this sentence, and the text is right now.
    is_checked: Mapped[bool] = mapped_column(Boolean, default=False)
    # You would publish this moment. Used to measure how good the suggestions are.
    is_starred: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    transcript: Mapped[Transcript] = relationship(back_populates="segments")
    speaker: Mapped[Speaker | None] = relationship()
    words: Mapped[list["TranscriptWord"]] = relationship(
        back_populates="segment",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TranscriptWord.position",
    )


class TranscriptWord(Base):
    """An hour of speech has about 9,000 of these."""

    __tablename__ = "transcript_words"
    __table_args__ = (one_of("filler", Filler),)

    segment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transcript_segments.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    # None for words that you typed.
    confidence: Mapped[float | None] = mapped_column(Float, default=None)
    filler: Mapped[str | None] = mapped_column(String(8), default=None)

    segment: Mapped[TranscriptSegment] = relationship(back_populates="words")
