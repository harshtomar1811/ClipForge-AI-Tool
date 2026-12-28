"""Create shots, clip framings, face tracks and crop parts.

Revision: 0005
Previous: 0004
Created: 2026-12-28
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | None = None
depends_on: str | None = None

_OLD_KINDS = (
    "source",
    "steady",
    "audio",
    "preview",
    "thumbnail",
    "words",
    "speakers",
    "transcript",
)
_NEW_KINDS = (*_OLD_KINDS, "shots")


def _allow_kinds(kinds: tuple[str, ...]) -> None:
    """Change which kinds of files the database accepts. Migration 0003 explains how."""
    name = op.f("ck_media_assets_kind_valid")
    with op.batch_alter_table("media_assets") as table:
        table.drop_constraint(name, type_="check")
        table.create_check_constraint(name, f"kind IN ({', '.join(repr(k) for k in kinds)})")


def upgrade() -> None:
    _allow_kinds(_NEW_KINDS)
    op.create_table(
        "shots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_shots_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shots")),
        sa.UniqueConstraint("project_id", "position", name=op.f("uq_shots_project_id")),
    )
    op.create_table(
        "clip_framings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clip_id", sa.Uuid(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("people", sa.Integer(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["clip_id"],
            ["clips.id"],
            name=op.f("fk_clip_framings_clip_id_clips"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clip_framings")),
        sa.UniqueConstraint("clip_id", name=op.f("uq_clip_framings_clip_id")),
    )
    op.create_table(
        "face_tracks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("framing_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("shot", sa.Integer(), nullable=False),
        sa.Column("person", sa.Integer(), nullable=False),
        sa.Column("speaker_id", sa.Uuid(), nullable=True),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("talking", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["framing_id"],
            ["clip_framings.id"],
            name=op.f("fk_face_tracks_framing_id_clip_framings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["speaker_id"],
            ["speakers.id"],
            name=op.f("fk_face_tracks_speaker_id_speakers"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_face_tracks")),
        sa.UniqueConstraint("framing_id", "position", name=op.f("uq_face_tracks_framing_id")),
    )
    op.create_index("ix_face_tracks_speaker_id", "face_tracks", ["speaker_id"])
    op.create_table(
        "crop_parts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clip_id", sa.Uuid(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("layout", sa.String(length=16), nullable=False),
        sa.Column("people", sa.JSON(), nullable=False),
        sa.Column("windows", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("is_manual", sa.Boolean(), nullable=False),
        sa.Column("is_checked", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "layout IN ('single', 'split', 'fit', 'centre')",
            name=op.f("ck_crop_parts_layout_valid"),
        ),
        sa.CheckConstraint(
            "reason IN ('one_person', 'speaker', 'group', 'both_talk', 'no_face', 'screen', "
            "'unclear', 'small_faces', 'manual')",
            name=op.f("ck_crop_parts_reason_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["clip_id"],
            ["clips.id"],
            name=op.f("fk_crop_parts_clip_id_clips"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crop_parts")),
    )
    op.create_index("ix_crop_parts_clip_id", "crop_parts", ["clip_id"])


def downgrade() -> None:
    op.drop_index("ix_crop_parts_clip_id", table_name="crop_parts")
    op.drop_table("crop_parts")
    op.drop_index("ix_face_tracks_speaker_id", table_name="face_tracks")
    op.drop_table("face_tracks")
    op.drop_table("clip_framings")
    op.drop_table("shots")
    op.execute("DELETE FROM jobs WHERE stage IN ('shots', 'framing', 'check_video')")
    op.execute("DELETE FROM media_assets WHERE kind = 'shots'")
    _allow_kinds(_OLD_KINDS)
