"""Genials their owner paused (ADR 0076).

services/api writes a row; the worker's genial requests job pauses the genial in the engine
(agent.persona_pauses, by "owner", and its schedules) and lifts that when the row goes.

Revision ID: 0068
Revises: 0067
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0068"
down_revision: str | Sequence[str] | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "genial_pauses",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column(
            "paused_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_genial_pauses_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", name=op.f("pk_genial_pauses")),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("genial_pauses", schema="platform")
