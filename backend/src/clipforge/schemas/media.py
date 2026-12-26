"""Facts about media files, as they travel between stages, database and API."""

import uuid
from fractions import Fraction
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field

from clipforge.db.models import AssetKind, MediaAsset


class AssetResult(BaseModel):
    """What a stage reports about the file it made.

    A stage runs in another process and answers with JSON. This model checks that
    answer before anything reaches the database.
    """

    model_config = ConfigDict(extra="forbid")

    path: str
    size_bytes: int = Field(gt=0)
    sha256: str | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    frame_rate_num: int | None = None
    frame_rate_den: int | None = None
    details: dict[str, Any] = {}
    # Only the download sets this.
    title: str | None = None


class SourceFacts(BaseModel):
    """What later stages need to know about their input file."""

    duration_ms: int
    frame_rate_num: int
    frame_rate_den: int
    video_stream: int
    audio_stream: int

    @property
    def frame_rate(self) -> Fraction:
        return Fraction(self.frame_rate_num, self.frame_rate_den)

    @classmethod
    def of(cls, asset: MediaAsset) -> Self:
        return cls.model_validate(
            {
                "duration_ms": asset.duration_ms,
                "frame_rate_num": asset.frame_rate_num,
                "frame_rate_den": asset.frame_rate_den,
                "video_stream": asset.details["video_stream"],
                "audio_stream": asset.details["audio_stream"],
            }
        )


class AssetRead(BaseModel):
    """A file of a project, as the web page sees it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: AssetKind
    size_bytes: int
    duration_ms: int | None
    width: int | None
    height: int | None
    frame_rate: float | None
    details: dict[str, Any]

    @classmethod
    def of(cls, asset: MediaAsset) -> Self:
        rate = asset.frame_rate
        return cls(
            id=asset.id,
            kind=AssetKind(asset.kind),
            size_bytes=asset.size_bytes,
            duration_ms=asset.duration_ms,
            width=asset.width,
            height=asset.height,
            frame_rate=round(float(rate), 3) if rate else None,
            details=asset.details,
        )
