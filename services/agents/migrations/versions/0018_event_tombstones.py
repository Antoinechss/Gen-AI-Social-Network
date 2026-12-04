"""Deleted events stay as tombstones that keep their idempotency key.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-02 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "memory_events",
        sa.Column("deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="agent",
    )


def downgrade() -> None:
    # Tombstones would become live events with no words.
    op.execute("DELETE FROM agent.memory_events WHERE deleted")
    op.drop_column("memory_events", "deleted", schema="agent")
