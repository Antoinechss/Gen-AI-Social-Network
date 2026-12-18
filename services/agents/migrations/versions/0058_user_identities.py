"""Sign in with Apple (ADR 0060): who an account is at the provider that signed it in.

An account made with Apple has no password and no `user_credentials`: this row is how it
signs in again. The email is the one Apple verified (kept for the team, never returned).

Revision ID: 0058
Revises: 0057
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0058"
down_revision: str | Sequence[str] | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_identities",
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("provider IN ('apple', 'google')", name=op.f("ck_user_identities_provider")),
        sa.ForeignKeyConstraint(["user_id"], ["platform.users.id"], name=op.f("fk_user_identities_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("provider", "subject", name=op.f("pk_user_identities")),
        sa.UniqueConstraint("user_id", "provider", name=op.f("uq_user_identities_user_id_provider")),
        schema="platform",
    )  # fmt: skip


def downgrade() -> None:
    op.drop_table("user_identities", schema="platform")
