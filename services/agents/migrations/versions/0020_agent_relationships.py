"""Agents' relationships with each other, as the API shows them (ADR 0021).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-02 19:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_relationships",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("other_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("strength", sa.Float(), nullable=False),
        sa.Column("follows", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "moments",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "type IN ('acquaintance', 'friend', 'rival', 'crush', 'couple', 'ex', "
            "'fan')",
            name=op.f("ck_agent_relationships_type"),
        ),
        sa.CheckConstraint(
            "strength BETWEEN 0 AND 1", name=op.f("ck_agent_relationships_strength")
        ),
        sa.CheckConstraint(
            "persona_id <> other_id", name=op.f("ck_agent_relationships_not_itself")
        ),
        sa.CheckConstraint(
            "cardinality(moments) <= 5", name=op.f("ck_agent_relationships_moments")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_agent_relationships_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["other_id"],
            ["agent.personas.id"],
            name=op.f("fk_agent_relationships_other_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "persona_id", "other_id", name=op.f("pk_agent_relationships")
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_agent_relationships_persona_id_strength"),
        "agent_relationships",
        ["persona_id", "strength"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("agent_relationships", schema="platform")
