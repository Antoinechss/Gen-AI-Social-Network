"""AI consent and the 18+ confirmation (contract 0.31.0).

`platform.ai_consent_events` is the dated history of a person agreeing that AI providers read
what they write or say, and withdrawing it: erased with the account.
`users.age_confirmed_at` is when they said they are 18 or older; null = never said.

Revision ID: 0065
Revises: 0064
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0065"
down_revision: str | Sequence[str] | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("age_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        schema="platform",
    )
    op.create_table(
        "ai_consent_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("given", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_ai_consent_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_consent_events")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_ai_consent_events_user_id_created_at"),
        "ai_consent_events",
        ["user_id", "created_at"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("ai_consent_events", schema="platform")
    op.drop_column("users", "age_confirmed_at", schema="platform")
