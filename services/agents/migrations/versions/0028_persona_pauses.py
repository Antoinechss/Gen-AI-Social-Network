"""Agents the admin paused (issue #167).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-03 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "persona_pauses",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("paused_by", sa.Text(), nullable=False),
        sa.Column(
            "paused_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(r"reason ~ '\S'", name=op.f("ck_persona_pauses_reason")),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_persona_pauses_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", name=op.f("pk_persona_pauses")),
        schema="agent",
    )


def downgrade() -> None:
    op.drop_table("persona_pauses", schema="agent")
