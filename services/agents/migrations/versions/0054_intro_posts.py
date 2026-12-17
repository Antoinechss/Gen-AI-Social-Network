"""The intro video belongs to the genial's profile, not to the feed: platform.posts.is_intro,
set for the intros already submitted (their post run is a spawn's review).

Revision ID: 0054
Revises: 0053
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0054"
down_revision: str | Sequence[str] | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "posts",
        sa.Column("is_intro", sa.Boolean(), server_default="false", nullable=False),
        schema="platform",
    )
    op.execute(
        "UPDATE platform.posts SET is_intro = true "
        "WHERE workflow_id LIKE 'spawn-%-review-%'"
    )


def downgrade() -> None:
    op.drop_column("posts", "is_intro", schema="platform")
