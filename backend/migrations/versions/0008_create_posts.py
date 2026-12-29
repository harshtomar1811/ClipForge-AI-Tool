"""Create accounts, posts and their history.

Revision: 0008
Previous: 0007
Created: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | None = None
depends_on: str | None = None

PLATFORMS = "platform IN ('youtube', 'instagram', 'tiktok')"
STATES = (
    "status IN ('draft', 'planned', 'publishing', 'published', 'your_turn', 'missed', "
    "'unclear', 'failed')"
)
TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "social_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("tokens", sa.Text(), nullable=False),
        sa.Column("tokens_number", sa.Integer(), nullable=False),
        sa.Column("expires_at", TIME, nullable=True),
        sa.Column("problem", sa.Text(), nullable=False),
        sa.Column("connected_at", TIME, nullable=False),
        sa.Column("verified_at", TIME, nullable=True),
        sa.CheckConstraint(PLATFORMS, name=op.f("ck_social_accounts_platform_valid")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_social_accounts")),
        sa.UniqueConstraint("platform", "external_id", name=op.f("uq_social_accounts_platform")),
    )
    op.create_table(
        "social_logins",
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("verifier", sa.Text(), nullable=False),
        sa.Column("expires_at", TIME, nullable=False),
        sa.CheckConstraint(PLATFORMS, name=op.f("ck_social_logins_platform_valid")),
        sa.PrimaryKeyConstraint("state_hash", name=op.f("pk_social_logins")),
    )
    op.create_table(
        "posts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("account_name", sa.String(100), nullable=False),
        sa.Column("render_id", sa.Uuid(), nullable=True),
        sa.Column("clip_title", sa.String(200), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("due_at", TIME, nullable=True),
        sa.Column("time_zone", sa.String(64), nullable=False),
        sa.Column("approved_at", TIME, nullable=True),
        sa.Column("approved_content", sa.String(64), nullable=False),
        sa.Column("rights_confirmed_at", TIME, nullable=True),
        sa.Column("claim", sa.Uuid(), nullable=True),
        sa.Column("claimed_at", TIME, nullable=True),
        sa.Column("next_at", TIME, nullable=True),
        sa.Column("began_at", TIME, nullable=True),
        sa.Column("upload_id", sa.String(128), nullable=False),
        sa.Column("upload_address", sa.Text(), nullable=False),
        sa.Column("sent_bytes", sa.BigInteger(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        sa.Column("released_at", TIME, nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=False),
        sa.Column("problem_code", sa.String(64), nullable=False),
        sa.Column("trouble", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("link", sa.Text(), nullable=False),
        sa.Column("published_at", TIME, nullable=True),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.CheckConstraint(PLATFORMS, name=op.f("ck_posts_platform_valid")),
        sa.CheckConstraint(STATES, name=op.f("ck_posts_status_valid")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["social_accounts.id"],
            name=op.f("fk_posts_account_id_social_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["render_id"],
            ["renders.id"],
            name=op.f("fk_posts_render_id_renders"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_posts")),
    )
    op.create_index("ix_posts_status_due_at", "posts", ["status", "due_at"])
    op.create_index("ix_posts_render_id", "posts", ["render_id"])
    op.create_index("ix_posts_account_id", "posts", ["account_id"])
    op.create_table(
        "post_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("at", TIME, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("is_problem", sa.Boolean(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["posts.id"],
            name=op.f("fk_post_events_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_post_events")),
    )
    op.create_index("ix_post_events_post_id", "post_events", ["post_id"])


def downgrade() -> None:
    op.drop_table("post_events")
    op.drop_table("posts")
    op.drop_table("social_logins")
    op.drop_table("social_accounts")
