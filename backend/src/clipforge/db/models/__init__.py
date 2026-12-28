"""All tables. Alembic imports this module to see the complete database."""

from clipforge.db.models.app_setting import AppSetting
from clipforge.db.models.framing import ClipFraming, CropPart, FaceTrack, Shot
from clipforge.db.models.highlight import CandidateStatus, Clip, ClipCandidate, HighlightRun
from clipforge.db.models.job import Job, JobQueue, JobStatus
from clipforge.db.models.media_asset import AssetKind, MediaAsset
from clipforge.db.models.project import Project, SourceType
from clipforge.db.models.transcript import (
    Speaker,
    Transcript,
    TranscriptSegment,
    TranscriptWord,
)

__all__ = [
    "AppSetting",
    "AssetKind",
    "CandidateStatus",
    "Clip",
    "ClipCandidate",
    "ClipFraming",
    "CropPart",
    "FaceTrack",
    "HighlightRun",
    "Job",
    "JobQueue",
    "JobStatus",
    "MediaAsset",
    "Project",
    "Shot",
    "SourceType",
    "Speaker",
    "Transcript",
    "TranscriptSegment",
    "TranscriptWord",
]
