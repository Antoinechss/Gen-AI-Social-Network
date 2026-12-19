"""Voice notes sent, for the 5 a day of "Express your vision" (ADR 0063).

Who and when, and nothing of the note. Swept after a day, and erased with the account.

Revision ID: 0063
Revises: 0062
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0063"
down_revision: str | Sequence[str] | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vision_uses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_vision_uses_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vision_uses")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_vision_uses_user_id_created_at"),
        "vision_uses",
        ["user_id", "created_at"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("vision_uses", schema="platform")
