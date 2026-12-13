"""The pipeline's own state of a spawn: the run (persona file, looks, voices, costs).

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-13 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0038"
down_revision: str | Sequence[str] | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "spawns",
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_column("spawns", "state", schema="platform")
