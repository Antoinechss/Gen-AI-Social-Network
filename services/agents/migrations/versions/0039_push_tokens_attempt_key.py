"""Push tokens, and the key and answer of a spawn form that was blocked.

`platform.push_tokens` holds the Expo token of each signed-in device (contract 0.16.0,
`PUT`/`DELETE /me/push-token`). A token belongs to one account: it is the key, so
registering it again moves it.

`spawn_attempts` gains the `Idempotency-Key` a form came with and, for a blocked form, the
fixed sentence it was refused with: the same key again gets that answer, without a new
judgement or a new count (docs/plans/spawn-wiring.md, PR 6).

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-13 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0039"
down_revision: str | Sequence[str] | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "platform"


def upgrade() -> None:
    op.create_table(
        "push_tokens",
        sa.Column("token", sa.String(200), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(8), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("token", name=op.f("pk_push_tokens")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_push_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "platform IN ('ios', 'android')", name=op.f("ck_push_tokens_platform")
        ),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_push_tokens_user_id"), "push_tokens", ["user_id"], schema=SCHEMA
    )

    op.add_column(
        "spawn_attempts",
        sa.Column("idempotency_key", sa.Uuid(), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "spawn_attempts", sa.Column("refusal", sa.Text(), nullable=True), schema=SCHEMA
    )
    op.create_index(
        op.f("ix_spawn_attempts_user_id_idempotency_key"),
        "spawn_attempts",
        ["user_id", "idempotency_key"],
        schema=SCHEMA,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_spawn_attempts_user_id_idempotency_key"),
        table_name="spawn_attempts",
        schema=SCHEMA,
    )
    op.drop_column("spawn_attempts", "refusal", schema=SCHEMA)
    op.drop_column("spawn_attempts", "idempotency_key", schema=SCHEMA)
    op.drop_table("push_tokens", schema=SCHEMA)
