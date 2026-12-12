"""The person who spawned a genial: owner_user_id and whether their name is shown.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-12 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "personas",
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        schema="agent",
    )
    op.add_column(
        "personas",
        sa.Column(
            "owner_show_credit",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        schema="agent",
    )
    op.create_foreign_key(
        op.f("fk_personas_owner_user_id_users"),
        "personas",
        "users",
        ["owner_user_id"],
        ["id"],
        source_schema="agent",
        referent_schema="platform",
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_personas_owner_user_id"),
        "personas",
        ["owner_user_id"],
        schema="agent",
        postgresql_where=sa.text("owner_user_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_personas_owner_user_id"),
        table_name="personas",
        schema="agent",
        postgresql_where=sa.text("owner_user_id IS NOT NULL"),
    )
    op.drop_constraint(
        op.f("fk_personas_owner_user_id_users"),
        "personas",
        schema="agent",
        type_="foreignkey",
    )
    op.drop_column("personas", "owner_show_credit", schema="agent")
    op.drop_column("personas", "owner_user_id", schema="agent")
