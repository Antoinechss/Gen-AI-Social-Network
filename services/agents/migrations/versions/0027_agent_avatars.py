"""Agents' avatars: which of our files shows each one (issue #161, ADR 0027).

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-03 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0027"
down_revision: str | Sequence[str] | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_avatars",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            r"name ~ '^[0-9a-f-]{36}\.jpg$'", name=op.f("ck_agent_avatars_name")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_agent_avatars_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", name=op.f("pk_agent_avatars")),
        sa.UniqueConstraint("name", name=op.f("uq_agent_avatars_name")),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("agent_avatars", schema="platform")
