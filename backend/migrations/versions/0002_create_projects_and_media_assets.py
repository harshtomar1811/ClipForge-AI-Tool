"""Create projects and media_assets, and connect jobs to projects.

Revision: 0002
Previous: 0001
Created: 2026-12-26
"""

from contextlib import AbstractContextManager

import sqlalchemy as sa
from alembic import op
from alembic.operations.base import BatchOperations

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def _change_jobs() -> AbstractContextManager[BatchOperations]:
    """Change the jobs table on either database.

    PostgreSQL changes it in place. SQLite cannot add or remove a link between
    tables, so Alembic builds a new table there and copies the rows. It does not
    copy check rules, which is why they are listed again.
    """
    return op.batch_alter_table(
        "jobs",
        table_args=(
            sa.CheckConstraint("queue IN ('gpu', 'cpu')", name=op.f("ck_jobs_queue_valid")),
            sa.CheckConstraint(
                "status IN ('pending', 'processing', 'completed', 'failed', 'cancelled')",
                name=op.f("ck_jobs_status_valid"),
            ),
            sa.CheckConstraint(
                "progress >= 0 AND progress <= 1", name=op.f("ck_jobs_progress_range")
            ),
        ),
    )


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("import_options", sa.JSON(), nullable=False),
        sa.Column("rights_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('upload', 'youtube')", name=op.f("ck_projects_source_type_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index("ix_projects_created_at", "projects", ["created_at"])

    op.create_table(
        "media_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("frame_rate_num", sa.Integer(), nullable=True),
        sa.Column("frame_rate_den", sa.Integer(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('source', 'steady', 'audio', 'preview', 'thumbnail')",
            name=op.f("ck_media_assets_kind_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_media_assets_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_assets")),
        sa.UniqueConstraint("project_id", "kind", name=op.f("uq_media_assets_project_id")),
    )
    op.create_index("ix_media_assets_sha256", "media_assets", ["sha256"])

    with _change_jobs() as jobs:
        jobs.add_column(sa.Column("project_id", sa.Uuid(), nullable=True))
        jobs.create_foreign_key(
            op.f("fk_jobs_project_id_projects"),
            "projects",
            ["project_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index("ix_jobs_project_id", "jobs", ["project_id"])


def downgrade() -> None:
    # Project jobs mean nothing without their project.
    op.execute("DELETE FROM jobs WHERE project_id IS NOT NULL")
    op.drop_index("ix_jobs_project_id", table_name="jobs")
    with _change_jobs() as jobs:
        jobs.drop_constraint(op.f("fk_jobs_project_id_projects"), type_="foreignkey")
        jobs.drop_column("project_id")
    op.drop_index("ix_media_assets_sha256", table_name="media_assets")
    op.drop_table("media_assets")
    op.drop_index("ix_projects_created_at", table_name="projects")
    op.drop_table("projects")
