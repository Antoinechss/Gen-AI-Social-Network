"""Confirmed emails and account recovery (ADR 0060): when an address was confirmed, whether
the account must confirm it, when sessions stopped being valid, the codes, and what was
asked of the email layer.

The accounts that exist when this runs are never made to confirm: they keep their
addresses reserved (`confirmation_required` is false for them) and are only reminded.

Revision ID: 0057
Revises: 0056
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0057"
down_revision: str | Sequence[str] | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RESERVED = "email_confirmed_at IS NOT NULL OR NOT confirmation_required"


def upgrade() -> None:
    op.add_column("user_credentials", sa.Column("email_confirmed_at", sa.DateTime(timezone=True), nullable=True), schema="platform")  # fmt: skip
    op.add_column("user_credentials", sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True), schema="platform")  # fmt: skip
    # Existing rows get false (never refused); new ones, true.
    op.add_column("user_credentials", sa.Column("confirmation_required", sa.Boolean(), server_default=sa.false(), nullable=False), schema="platform")  # fmt: skip
    op.alter_column("user_credentials", "confirmation_required", server_default=sa.true(), schema="platform")  # fmt: skip
    # An address is reserved by confirmation, or by having had an account before this.
    op.drop_constraint(
        "uq_user_credentials_email", "user_credentials", schema="platform"
    )
    op.create_index("ix_user_credentials_email", "user_credentials", ["email"], schema="platform")  # fmt: skip
    op.create_index("uq_user_credentials_reserved_email", "user_credentials", ["email"], unique=True, schema="platform", postgresql_where=sa.text(RESERVED))  # fmt: skip

    op.add_column("users", sa.Column("tokens_valid_after", sa.DateTime(timezone=True), nullable=True), schema="platform")  # fmt: skip

    op.create_table(
        "email_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("purpose IN ('confirm', 'reset', 'change')", name=op.f("ck_email_codes_purpose")),
        sa.ForeignKeyConstraint(["user_id"], ["platform.users.id"], name=op.f("fk_email_codes_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_codes")),
        schema="platform",
    )  # fmt: skip
    op.create_index("ix_email_codes_user_id_created_at", "email_codes", ["user_id", "created_at"], schema="platform")  # fmt: skip

    # One row per request that could send an email: a keyed hash of the address (or of the
    # user for a password try), never the address or any text. For the limits and the cap.
    op.create_table(
        "email_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("subject_hash", sa.LargeBinary(), nullable=False),
        sa.Column("emailed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_events")),
        schema="platform",
    )  # fmt: skip
    op.create_index("ix_email_events_subject_hash_created_at", "email_events", ["subject_hash", "created_at"], schema="platform")  # fmt: skip
    op.create_index("ix_email_events_created_at", "email_events", ["created_at"], schema="platform")  # fmt: skip


def downgrade() -> None:
    op.drop_table("email_events", schema="platform")
    op.drop_table("email_codes", schema="platform")
    op.drop_column("users", "tokens_valid_after", schema="platform")
    op.drop_index("uq_user_credentials_reserved_email", table_name="user_credentials", schema="platform")  # fmt: skip
    op.drop_index("ix_user_credentials_email", table_name="user_credentials", schema="platform")  # fmt: skip
    op.create_unique_constraint("uq_user_credentials_email", "user_credentials", ["email"], schema="platform")  # fmt: skip
    op.drop_column("user_credentials", "confirmation_required", schema="platform")
    op.drop_column("user_credentials", "reminded_at", schema="platform")
    op.drop_column("user_credentials", "email_confirmed_at", schema="platform")
