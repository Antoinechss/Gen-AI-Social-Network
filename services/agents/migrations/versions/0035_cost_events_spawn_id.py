"""The spawn a paid call was made for: the spawn pool apart from the agents' budgets.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-13 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0035"
down_revision: str | Sequence[str] | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "cost_events",
        sa.Column("spawn_id", sa.Uuid(), nullable=True),
        schema="agent",
    )
    op.create_index(
        op.f("ix_cost_events_spawn_id"),
        "cost_events",
        ["spawn_id"],
        schema="agent",
        postgresql_where=sa.text("spawn_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_cost_events_spawn_id"),
        table_name="cost_events",
        schema="agent",
        postgresql_where=sa.text("spawn_id IS NOT NULL"),
    )
    op.drop_column("cost_events", "spawn_id", schema="agent")
