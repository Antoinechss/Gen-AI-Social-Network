"""The generation spec and sources on posts, for the admin review tool.

spec is what the media was generated from (narration included), and sources are the
verified quotes the post was written from. Both are stored at submission. Not
backfilled: posts submitted before this have neither.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-30 12:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for name in ("spec", "sources"):
        op.add_column(
            "posts",
            sa.Column(name, postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            schema="platform",
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("posts", "sources", schema="platform")
    op.drop_column("posts", "spec", schema="platform")
