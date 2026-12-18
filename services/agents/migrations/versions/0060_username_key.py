"""Usernames with dots and underscores: the characters, and a key to compare them by (ADR 0062).

The check now allows `.` too, and only the characters and the length: the rest of the rule (no
`.` or `_` first, last or doubled) is the API's, so that older names stay valid. `username_key`
is the name without `.` and `_`, generated, with an index. It is not unique: the API serialises
sign-ups and renames of one key with a lock and checks it, because a unique index would fail
this migration, and so a deploy, if two older names ever shared a key.

Revision ID: 0060
Revises: 0059
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0060"
down_revision: str | Sequence[str] | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEY = "replace(replace(username, '.', ''), '_', '')"


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_users_username"), "users", schema="platform", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_users_username"),
        "users",
        "username ~ '^[a-z0-9._]{3,30}$'",
        schema="platform",
    )
    op.add_column(
        "users",
        sa.Column(
            "username_key", sa.Text(), sa.Computed(KEY, persisted=True), nullable=False
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_users_username_key"),
        "users",
        ["username_key"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_users_username_key"), "users", schema="platform")
    op.drop_column("users", "username_key", schema="platform")
    op.drop_constraint(
        op.f("ck_users_username"), "users", schema="platform", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_users_username"),
        "users",
        "username ~ '^[a-z0-9_]{3,30}$'",
        schema="platform",
    )
