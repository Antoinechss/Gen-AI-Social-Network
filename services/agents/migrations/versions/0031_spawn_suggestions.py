"""Spawning a genial: suggestions, their votes and daily attempts; reports and the
moderation log can be about a suggestion.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-04 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TARGETS = "target_type IN ('post', 'comment', 'username')"
NEW_TARGETS = "target_type IN ('post', 'comment', 'username', 'suggestion')"
OLD_ACTIONS = (
    "action IN ('keep', 'remove', 'mute_24h', 'mute_7d', 'ban', "
    "'appeal_accepted', 'appeal_rejected')"
)
NEW_ACTIONS = (
    "action IN ('keep', 'remove', 'mute_24h', 'mute_7d', 'ban', "
    "'appeal_accepted', 'appeal_rejected', 'list', 'approve', 'reject', 'spawn')"
)


def _created_at() -> sa.Column[object]:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )


def _user(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id"],
        ["platform.users.id"],
        name=op.f(f"fk_{table}_user_id_users"),
        ondelete="CASCADE",
    )


def _check(table: str, name: str, condition: str) -> None:
    constraint = op.f(f"ck_{table}_{name}")
    op.drop_constraint(constraint, table, schema="platform", type_="check")
    op.create_check_constraint(constraint, table, condition, schema="platform")


def _widen(table: str, length: int, was: int) -> None:
    op.alter_column(
        table,
        "target_type",
        type_=sa.String(length),
        existing_type=sa.String(was),
        existing_nullable=False,
        schema="platform",
    )


def upgrade() -> None:
    op.create_table(
        "suggestions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("concept", sa.Text(), nullable=False),
        sa.Column("niche", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "categories",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column(
            "show_credit", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("persona_id", sa.Uuid(), nullable=True),
        _created_at(),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('listed', 'in_review', 'approved', 'rejected', 'spawned')",
            name=op.f("ck_suggestions_status"),
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 50 AND "
            "char_length(concept) BETWEEN 20 AND 500 AND "
            "char_length(niche) BETWEEN 1 AND 60 AND char_length(city) <= 100",
            name=op.f("ck_suggestions_lengths"),
        ),
        sa.CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)",
            name=op.f("ck_suggestions_rejection"),
        ),
        _user("suggestions"),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_suggestions_persona_id_personas"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggestions")),
        sa.UniqueConstraint("persona_id", name=op.f("uq_suggestions_persona_id")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_suggestions_status_created_at"),
        "suggestions",
        ["status", "created_at"],
        schema="platform",
    )
    op.create_index(
        op.f("ix_suggestions_user_id_created_at"),
        "suggestions",
        ["user_id", "created_at"],
        schema="platform",
    )
    op.create_table(
        "suggestion_votes",
        sa.Column("suggestion_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["suggestion_id"],
            ["platform.suggestions.id"],
            name=op.f("fk_suggestion_votes_suggestion_id_suggestions"),
            ondelete="CASCADE",
        ),
        _user("suggestion_votes"),
        sa.PrimaryKeyConstraint(
            "suggestion_id", "user_id", name=op.f("pk_suggestion_votes")
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_suggestion_votes_user_id"),
        "suggestion_votes",
        ["user_id"],
        schema="platform",
    )
    op.create_table(
        "suggestion_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _created_at(),
        _user("suggestion_attempts"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggestion_attempts")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_suggestion_attempts_user_id_created_at"),
        "suggestion_attempts",
        ["user_id", "created_at"],
        schema="platform",
    )
    for table in ("reports", "moderation_decisions"):
        _widen(table, 16, 8)
        _check(table, "target_type", NEW_TARGETS)
    _check("moderation_decisions", "action", NEW_ACTIONS)


def downgrade() -> None:
    # The old checks can't hold these rows: they are removed.
    for table in ("reports", "moderation_decisions"):
        op.execute(f"DELETE FROM platform.{table} WHERE target_type = 'suggestion'")
        _check(table, "target_type", OLD_TARGETS)
        _widen(table, 8, 16)
    _check("moderation_decisions", "action", OLD_ACTIONS)
    op.drop_table("suggestion_attempts", schema="platform")
    op.drop_table("suggestion_votes", schema="platform")
    op.drop_table("suggestions", schema="platform")
