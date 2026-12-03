"""The shared video calendar (ADR 0028).

Revision ID: 0029
Revises: 0027
Create Date: 2026-12-03 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0029"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_video_days_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("day", "persona_id", name=op.f("pk_video_days")),
        schema="agent",
    )


def downgrade() -> None:
    op.drop_table("video_days", schema="agent")
