"""Invite codes for sign-up during the closed alpha: one use each, with an expiry.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-04 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invite_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False),
        sa.Column("last4", sa.String(length=4), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(r"label ~ '\S'", name=op.f("ck_invite_codes_label")),
        sa.CheckConstraint(
            "used_by IS NULL OR used_at IS NOT NULL",
            name=op.f("ck_invite_codes_used"),
        ),
        sa.CheckConstraint(
            "num_nulls(revoked_at, revoked_by) IN (0, 2)",
            name=op.f("ck_invite_codes_revoked"),
        ),
        sa.ForeignKeyConstraint(
            ["used_by"],
            ["platform.users.id"],
            name=op.f("fk_invite_codes_used_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invite_codes")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_invite_codes_code_hash")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_invite_codes_used_by"),
        "invite_codes",
        ["used_by"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("invite_codes", schema="platform")
