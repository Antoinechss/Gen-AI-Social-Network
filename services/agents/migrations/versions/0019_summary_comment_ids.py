"""Summaries keep the ids of the human comments they were made from.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-02 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("day_summaries", "chapter_summaries")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column(
                "comment_ids",
                postgresql.ARRAY(sa.Uuid()),
                server_default=sa.text("'{}'::uuid[]"),
                nullable=False,
            ),
            schema="agent",
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "comment_ids", schema="agent")
