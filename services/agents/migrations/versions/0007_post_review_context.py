"""Review context on posts, for the admin review tool.

workflow_id / workflow_run_id (the PostWorkflow run to signal), the plan's
rationale and the agent's critique are stored at submission; reviewed_at is set
when a decision is applied. Not backfilled: older posts have no decision time.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-27 15:38:22.616244

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "posts",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        schema="platform",
    )
    op.add_column(
        "posts", sa.Column("workflow_id", sa.Text(), nullable=True), schema="platform"
    )
    op.add_column(
        "posts",
        sa.Column("workflow_run_id", sa.Text(), nullable=True),
        schema="platform",
    )
    op.add_column(
        "posts", sa.Column("rationale", sa.Text(), nullable=True), schema="platform"
    )
    op.add_column(
        "posts",
        sa.Column("critique", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="platform",
    )
    op.create_index(
        "ix_posts_status_created_at",
        "posts",
        ["status", "created_at"],
        unique=False,
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_posts_status_created_at", table_name="posts", schema="platform")
    op.drop_column("posts", "critique", schema="platform")
    op.drop_column("posts", "rationale", schema="platform")
    op.drop_column("posts", "workflow_run_id", schema="platform")
    op.drop_column("posts", "workflow_id", schema="platform")
    op.drop_column("posts", "reviewed_at", schema="platform")
