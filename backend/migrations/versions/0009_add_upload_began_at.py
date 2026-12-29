"""Remember when the upload of a post began, because TikTok's address for it ends.

Revision: 0009
Previous: 0008
Created: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("upload_began_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("posts", "upload_began_at")
