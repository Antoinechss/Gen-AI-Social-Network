"""LLM spend ledger (daily budgets) and optional embeddings.

Embeddings become nullable: an approved post is remembered even when a daily budget
stops its embedding call. Downgrading fails (changing nothing) while such rows
exist; embed or delete them first.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29 16:58:47.673857

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "llm_spend",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=True),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("amount_eur", sa.Numeric(precision=16, scale=10), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount_eur >= 0", name=op.f("ck_llm_spend_amount_eur_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_llm_spend_persona_id_personas"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_spend")),
        schema="agent",
    )
    op.create_index(
        "ix_llm_spend_day_persona_id",
        "llm_spend",
        ["day", "persona_id"],
        unique=False,
        schema="agent",
    )
    op.alter_column(
        "life_events",
        "embedding",
        existing_type=Vector(1536),
        nullable=True,
        schema="agent",
    )
    op.alter_column(
        "post_memory",
        "topic_embedding",
        existing_type=Vector(1536),
        nullable=True,
        schema="agent",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        "post_memory",
        "topic_embedding",
        existing_type=Vector(1536),
        nullable=False,
        schema="agent",
    )
    op.alter_column(
        "life_events",
        "embedding",
        existing_type=Vector(1536),
        nullable=False,
        schema="agent",
    )
    op.drop_index("ix_llm_spend_day_persona_id", table_name="llm_spend", schema="agent")
    op.drop_table("llm_spend", schema="agent")
