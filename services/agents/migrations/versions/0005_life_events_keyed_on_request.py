"""Life events keyed on the approved post's request_id (unique, nullable).

Makes LogLifeEvent idempotent: a retried on_post_approved logs the event once.
Existing events keep a null key.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-27 15:07:38.235795

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "life_events", sa.Column("request_id", sa.Uuid(), nullable=True), schema="agent"
    )
    op.create_unique_constraint(
        op.f("uq_life_events_request_id"), "life_events", ["request_id"], schema="agent"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("uq_life_events_request_id"), "life_events", schema="agent", type_="unique"
    )
    op.drop_column("life_events", "request_id", schema="agent")
