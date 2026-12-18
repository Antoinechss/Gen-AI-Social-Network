"""Daily totals that outlive anonymous devices' events and views (ADR 0061).

`event_days` is a day's events of one kind from devices without an account: how many, and
how many devices. `view_days` is a day's views of one post from them: how many, the watch
time, how many were watched to the end. No device id is kept. The API's hourly sweep adds
to them just before it deletes the rows they sum up, after `API_ANONYMOUS_USAGE_DAYS` (90).

Revision ID: 0062
Revises: 0061
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0062"
down_revision: str | Sequence[str] | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "event_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("events", sa.Integer(), nullable=False),
        sa.Column("devices", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('app_open', 'app_close', 'post_view')",
            name=op.f("ck_event_days_kind"),
        ),
        sa.PrimaryKeyConstraint("day", "kind", name=op.f("pk_event_days")),
        schema="platform",
    )
    op.create_table(
        "view_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("watch_time_ms", sa.BigInteger(), nullable=False),
        sa.Column("completed", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_view_days_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("day", "post_id", name=op.f("pk_view_days")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_view_days_post_id"), "view_days", ["post_id"], schema="platform"
    )


def downgrade() -> None:
    op.drop_table("view_days", schema="platform")
    op.drop_table("event_days", schema="platform")
