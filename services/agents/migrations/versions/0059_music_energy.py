"""A bank track's energy (ADR 0057): calm, medium or high, measured at import.

Revision ID: 0059
Revises: 0058
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0059"
down_revision: str | Sequence[str] | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Tracks imported before keep NULL: their energy is measured when they are read.
    op.add_column(
        "music_bank",
        sa.Column("energy", sa.String(length=8), nullable=True),
        schema="agent",
    )


def downgrade() -> None:
    op.drop_column("music_bank", "energy", schema="agent")
