"""Sparks and nudges: the user's Sparks ledger and the nudges they paid for.

`platform.sparks_ledger` holds a user's Sparks as lines (a purchase adds, a nudge or an
extra photo or video takes); the balance is their sum. Purchases are simulated for now.
`platform.genial_nudges` holds the nudge texts, for the agents to read (contract 0.18.0).

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-13 23:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0043"
down_revision: str | Sequence[str] | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "platform"


def upgrade() -> None:
    op.create_table(
        "sparks_ledger",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(8), nullable=False),
        sa.Column("ref", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reason IN ('purchase', 'nudge', 'photo', 'video')",
            name=op.f("ck_sparks_ledger_reason"),
        ),
        sa.CheckConstraint("delta <> 0", name=op.f("ck_sparks_ledger_delta")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_sparks_ledger_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sparks_ledger")),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_sparks_ledger_user_id"), "sparks_ledger", ["user_id"], schema=SCHEMA
    )
    op.create_index(
        "uq_sparks_ledger_idempotency",
        "sparks_ledger",
        ["user_id", "idempotency_key"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_table(
        "genial_nudges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_genial_nudges_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_genial_nudges_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_genial_nudges")),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_genial_nudges_persona_id_created_at"),
        "genial_nudges",
        ["persona_id", "created_at"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("genial_nudges", schema=SCHEMA)
    op.drop_table("sparks_ledger", schema=SCHEMA)
