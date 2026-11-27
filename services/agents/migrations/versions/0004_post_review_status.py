"""Post review status: pending_review -> published | rejected (with a reason).

Existing posts with published_at are backfilled as published; a check keeps
status = published exactly when published_at is set.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-27 14:50:53.824764

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "posts",
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'pending_review'"),
            nullable=False,
        ),
        schema="platform",
    )
    op.add_column(
        "posts",
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        schema="platform",
    )
    op.execute(
        "UPDATE platform.posts SET status = 'published' WHERE published_at IS NOT NULL"
    )
    op.create_check_constraint(
        op.f("ck_posts_status"),
        "posts",
        "status IN ('pending_review', 'published', 'rejected')",
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_posts_published_at"),
        "posts",
        "(status = 'published') = (published_at IS NOT NULL)",
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("ck_posts_published_at"), "posts", schema="platform", type_="check"
    )
    op.drop_constraint(
        op.f("ck_posts_status"), "posts", schema="platform", type_="check"
    )
    op.drop_column("posts", "rejection_reason", schema="platform")
    op.drop_column("posts", "status", schema="platform")
