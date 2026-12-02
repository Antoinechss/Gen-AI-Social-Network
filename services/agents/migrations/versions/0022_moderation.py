"""Moderation of human comments and usernames: what an admin should look at, and
what was blocked (ADR 0023).

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-02 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "moderation_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=8), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tier", sa.String(length=8), nullable=False),
        sa.Column(
            "scores",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("would_block", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "target_type IN ('comment', 'username')",
            name=op.f("ck_moderation_items_target_type"),
        ),
        sa.CheckConstraint(
            "tier IN ('queue', 'pending')", name=op.f("ck_moderation_items_tier")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_moderation_items_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moderation_items")),
        sa.UniqueConstraint(
            "target_type",
            "target_id",
            name=op.f("uq_moderation_items_target_type_target_id"),
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_moderation_items_tier_created_at"),
        "moderation_items",
        ["tier", "created_at"],
        schema="platform",
    )
    op.create_table(
        "moderation_blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("categories", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_moderation_blocks_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moderation_blocks")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_moderation_blocks_user_id_text_hash_created_at"),
        "moderation_blocks",
        ["user_id", "text_hash", "created_at"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("moderation_blocks", schema="platform")
    op.drop_table("moderation_items", schema="platform")
