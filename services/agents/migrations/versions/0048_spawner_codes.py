"""Spawner codes (ADR 0048): who may spawn a genial, the codes that unlock it, the extra
spawns the owner grants, and the tries at guessing a code.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-15 19:00:00.000000

"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0048"
down_revision: str | Sequence[str] | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _created_at() -> sa.Column[Any]:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "spawner_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=False),
        _created_at(),
        sa.Column("redeemed_by", sa.Uuid(), nullable=True),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "code ~ '^GNL-[A-Z0-9]{4}-[A-Z0-9]{4}$'",
            name=op.f("ck_spawner_codes_code"),
        ),
        sa.CheckConstraint(
            "redeemed_by IS NULL OR redeemed_at IS NOT NULL",
            name=op.f("ck_spawner_codes_redeemed"),
        ),
        sa.CheckConstraint(
            "num_nulls(revoked_at, revoked_by) IN (0, 2)",
            name=op.f("ck_spawner_codes_revoked"),
        ),
        sa.CheckConstraint(
            "redeemed_at IS NULL OR revoked_at IS NULL",
            name=op.f("ck_spawner_codes_unused_when_revoked"),
        ),
        sa.ForeignKeyConstraint(
            ["redeemed_by"],
            ["platform.users.id"],
            name=op.f("fk_spawner_codes_redeemed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawner_codes")),
        sa.UniqueConstraint("code", name=op.f("uq_spawner_codes_code")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_spawner_codes_redeemed_by"),
        "spawner_codes",
        ["redeemed_by"],
        schema="platform",
    )
    op.create_table(
        "spawners",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("code_id", sa.Uuid(), nullable=True),
        sa.Column("bonus", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "since",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('code', 'admin')", name=op.f("ck_spawners_source")
        ),
        sa.CheckConstraint("bonus >= 0", name=op.f("ck_spawners_bonus")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_spawners_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["code_id"],
            ["platform.spawner_codes.id"],
            name=op.f("fk_spawners_code_id_spawner_codes"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_spawners")),
        schema="platform",
    )
    op.create_table(
        "spawner_grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("granted_by", sa.Text(), nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "kind IN ('spawner', 'bonus')", name=op.f("ck_spawner_grants_kind")
        ),
        sa.CheckConstraint(r"reason ~ '\S'", name=op.f("ck_spawner_grants_reason")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_spawner_grants_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawner_grants")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_spawner_grants_user_id_created_at"),
        "spawner_grants",
        ["user_id", "created_at"],
        schema="platform",
    )
    op.create_table(
        "spawner_code_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_spawner_code_attempts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawner_code_attempts")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_spawner_code_attempts_user_id_created_at"),
        "spawner_code_attempts",
        ["user_id", "created_at"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("spawner_code_attempts", schema="platform")
    op.drop_table("spawner_grants", schema="platform")
    op.drop_table("spawners", schema="platform")
    op.drop_table("spawner_codes", schema="platform")
