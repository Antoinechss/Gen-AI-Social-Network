"""Moderation sanctions: removed comments, restrictions with their appeals, and the log
of every decision (issue #101, ADR 0023).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-03 10:00:00.000000

"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0025"
down_revision: str | Sequence[str] | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")


def _at(name: str, *, nullable: bool = True) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.add_column("comments", _at("removed_at"), schema="platform")
    op.create_check_constraint(
        op.f("ck_comments_removed_is_hidden"),
        "comments",
        "removed_at IS NULL OR hidden_at IS NOT NULL",
        schema="platform",
    )
    op.create_table(
        "restrictions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("comment_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False
        ),
        _at("ends_at"),
        _at("lifted_at"),
        sa.Column("appeal_text", sa.Text(), nullable=True),
        sa.Column("appeal_status", sa.String(length=8), nullable=True),
        _at("appealed_at"),
        _at("appeal_decided_at"),
        sa.CheckConstraint(
            "kind IN ('comment_hidden', 'muted', 'banned')",
            name=op.f("ck_restrictions_kind"),
        ),
        sa.CheckConstraint(
            r"reason ~ '\S' AND char_length(reason) <= 500",
            name=op.f("ck_restrictions_reason"),
        ),
        sa.CheckConstraint(
            "(kind = 'muted') = (ends_at IS NOT NULL)",
            name=op.f("ck_restrictions_ends"),
        ),
        sa.CheckConstraint(
            "appeal_status IN ('open', 'accepted', 'rejected')",
            name=op.f("ck_restrictions_appeal_status"),
        ),
        sa.CheckConstraint(
            "(appeal_status IS NULL) = (appeal_text IS NULL) "
            "AND (appeal_status IS NULL) = (appealed_at IS NULL)",
            name=op.f("ck_restrictions_appeal"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_restrictions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restrictions")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_restrictions_user_id_created_at"),
        "restrictions",
        ["user_id", "created_at"],
        schema="platform",
    )
    op.create_index(
        op.f("ix_restrictions_appeal_status_appealed_at"),
        "restrictions",
        ["appeal_status", "appealed_at"],
        schema="platform",
    )
    op.create_table(
        "moderation_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False
        ),
        sa.Column("decided_by", sa.Text(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("target_type", sa.String(length=8), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "action IN ('keep', 'remove', 'mute_24h', 'mute_7d', 'ban', "
            "'appeal_accepted', 'appeal_rejected')",
            name=op.f("ck_moderation_decisions_action"),
        ),
        sa.CheckConstraint(
            "target_type IN ('post', 'comment', 'username')",
            name=op.f("ck_moderation_decisions_target_type"),
        ),
        sa.CheckConstraint(
            r"decided_by ~ '\S'", name=op.f("ck_moderation_decisions_decided_by")
        ),
        sa.CheckConstraint(
            r"reason IS NULL OR reason ~ '\S'",
            name=op.f("ck_moderation_decisions_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_moderation_decisions_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moderation_decisions")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_moderation_decisions_created_at"),
        "moderation_decisions",
        ["created_at"],
        schema="platform",
    )
    op.create_index(
        op.f("ix_moderation_decisions_user_id"),
        "moderation_decisions",
        ["user_id"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("moderation_decisions", schema="platform")
    op.drop_table("restrictions", schema="platform")
    op.drop_constraint(
        op.f("ck_comments_removed_is_hidden"),
        "comments",
        schema="platform",
        type_="check",
    )
    op.drop_column("comments", "removed_at", schema="platform")
