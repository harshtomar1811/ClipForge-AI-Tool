"""Create highlight runs, clip candidates and clips, and stars for sentences.

Revision: 0004
Previous: 0003
Created: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "transcript_segments",
        sa.Column("is_starred", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "highlight_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("transcript_id", sa.Uuid(), nullable=False),
        sa.Column("min_ms", sa.Integer(), nullable=False),
        sa.Column("max_ms", sa.Integer(), nullable=False),
        sa.Column("wanted", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(length=200), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("prompt_version", sa.String(length=16), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("possible", sa.Integer(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_highlight_runs_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["transcript_id"],
            ["transcripts.id"],
            name=op.f("fk_highlight_runs_transcript_id_transcripts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_highlight_runs")),
    )
    op.create_index("ix_highlight_runs_project_id", "highlight_runs", ["project_id"])
    op.create_index("ix_highlight_runs_transcript_id", "highlight_runs", ["transcript_id"])
    op.create_table(
        "clip_candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("measured", sa.JSON(), nullable=False),
        sa.Column("ratings", sa.JSON(), nullable=False),
        sa.Column("headlines", sa.JSON(), nullable=False),
        sa.Column("twins", sa.JSON(), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.CheckConstraint(
            "status IN ('suggested', 'accepted', 'rejected')",
            name=op.f("ck_clip_candidates_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["highlight_runs.id"],
            name=op.f("fk_clip_candidates_run_id_highlight_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clip_candidates")),
        sa.UniqueConstraint("run_id", "position", name=op.f("uq_clip_candidates_run_id")),
    )
    op.create_table(
        "clips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["clip_candidates.id"],
            name=op.f("fk_clips_candidate_id_clip_candidates"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_clips_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clips")),
        sa.UniqueConstraint("candidate_id", name=op.f("uq_clips_candidate_id")),
    )
    op.create_index("ix_clips_project_id", "clips", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_clips_project_id", table_name="clips")
    op.drop_table("clips")
    op.drop_table("clip_candidates")
    op.drop_index("ix_highlight_runs_transcript_id", table_name="highlight_runs")
    op.drop_index("ix_highlight_runs_project_id", table_name="highlight_runs")
    op.drop_table("highlight_runs")
    op.execute("DELETE FROM jobs WHERE stage = 'highlights'")
    op.drop_column("transcript_segments", "is_starred")
