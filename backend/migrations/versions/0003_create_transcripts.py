"""Create transcripts, speakers, segments and words.

Revision: 0003
Previous: 0002
Created: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None

_OLD_KINDS = ("source", "steady", "audio", "preview", "thumbnail")
_NEW_KINDS = (*_OLD_KINDS, "words", "speakers", "transcript")


def _allow_kinds(kinds: tuple[str, ...]) -> None:
    """Change which kinds of files the database accepts.

    PostgreSQL replaces the rule. SQLite cannot, so there Alembic builds a new table
    with the new rule and copies the rows. No other table points to this one, so
    nothing is deleted along the way.
    """
    name = op.f("ck_media_assets_kind_valid")
    with op.batch_alter_table("media_assets") as table:
        table.drop_constraint(name, type_="check")
        table.create_check_constraint(name, f"kind IN ({', '.join(repr(k) for k in kinds)})")


def upgrade() -> None:
    op.add_column("projects", sa.Column("language", sa.String(length=16), nullable=True))
    op.add_column("projects", sa.Column("speaker_count", sa.Integer(), nullable=True))
    _allow_kinds(_NEW_KINDS)

    op.create_table(
        "transcripts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("marks", sa.JSON(), nullable=False),
        sa.Column("runs", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "language IN ('en', 'hi', 'hinglish')", name=op.f("ck_transcripts_language_valid")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_transcripts_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcripts")),
        sa.UniqueConstraint("project_id", "version", name=op.f("uq_transcripts_project_id")),
    )
    op.create_table(
        "speakers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("transcript_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(
            ["transcript_id"],
            ["transcripts.id"],
            name=op.f("fk_speakers_transcript_id_transcripts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_speakers")),
        sa.UniqueConstraint("transcript_id", "position", name=op.f("uq_speakers_transcript_id")),
    )
    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("transcript_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("speaker_id", sa.Uuid(), nullable=True),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("is_checked", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["speaker_id"],
            ["speakers.id"],
            name=op.f("fk_transcript_segments_speaker_id_speakers"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["transcript_id"],
            ["transcripts.id"],
            name=op.f("fk_transcript_segments_transcript_id_transcripts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcript_segments")),
        sa.UniqueConstraint(
            "transcript_id", "position", name=op.f("uq_transcript_segments_transcript_id")
        ),
    )
    op.create_index("ix_transcript_segments_speaker_id", "transcript_segments", ["speaker_id"])
    op.create_table(
        "transcript_words",
        sa.Column("segment_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("filler", sa.String(length=8), nullable=True),
        sa.CheckConstraint(
            "filler IN ('sound', 'word')", name=op.f("ck_transcript_words_filler_valid")
        ),
        sa.ForeignKeyConstraint(
            ["segment_id"],
            ["transcript_segments.id"],
            name=op.f("fk_transcript_words_segment_id_transcript_segments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("segment_id", "position", name=op.f("pk_transcript_words")),
    )


def downgrade() -> None:
    op.drop_table("transcript_words")
    op.drop_index("ix_transcript_segments_speaker_id", table_name="transcript_segments")
    op.drop_table("transcript_segments")
    op.drop_table("speakers")
    op.drop_table("transcripts")
    op.execute("DELETE FROM jobs WHERE stage IN ('transcribe', 'speakers', 'transcript')")
    op.execute("DELETE FROM media_assets WHERE kind IN ('words', 'speakers', 'transcript')")
    _allow_kinds(_OLD_KINDS)
    op.drop_column("projects", "speaker_count")
    op.drop_column("projects", "language")
