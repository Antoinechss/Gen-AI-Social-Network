"""Archived genials (issue: archive the five human genials): reversible, nothing deleted.

An archived genial's profile, posts and comments leave the app and the API's public lists,
and its schedules stop. The columns are outside the persona JSON on purpose: `personas sync`
replaces the JSON, and an archive must survive it.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-12 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "personas",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        schema="agent",
    )
    op.add_column(
        "personas", sa.Column("archived_by", sa.Text(), nullable=True), schema="agent"
    )
    op.add_column(
        "personas",
        sa.Column("archived_reason", sa.Text(), nullable=True),
        schema="agent",
    )
    op.create_check_constraint(
        op.f("ck_personas_archive_complete"),
        "personas",
        r"(archived_at IS NULL AND archived_by IS NULL AND archived_reason IS NULL) "
        r"OR (archived_at IS NOT NULL AND coalesce(archived_by ~ '\S', false) "
        r"AND coalesce(archived_reason ~ '\S', false))",
        schema="agent",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_personas_archive_complete"), "personas", schema="agent")
    op.drop_column("personas", "archived_reason", schema="agent")
    op.drop_column("personas", "archived_by", schema="agent")
    op.drop_column("personas", "archived_at", schema="agent")
