"""Why a post run was dropped, rejected or failed (agent.post_run_reasons), for the admin's Engine page.

Revision ID: 0060
Revises: 0059
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0060"
down_revision: str | Sequence[str] | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "post_run_reasons",
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('dropped', 'failed')",
            name=op.f("ck_post_run_reasons_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_post_run_reasons_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", name=op.f("pk_post_run_reasons")),
        schema="agent",
    )
    op.create_index(
        op.f("ix_post_run_reasons_persona_id_created_at"),
        "post_run_reasons",
        ["persona_id", "created_at"],
        schema="agent",
    )


def downgrade() -> None:
    op.drop_table("post_run_reasons", schema="agent")
