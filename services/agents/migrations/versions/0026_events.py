"""Our own analytics: an append-only log of app opens, closes and post views, with no
address and nothing about the device but its random id (issue #102).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-03 11:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0026"
down_revision: str | Sequence[str] | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("post_id", sa.Uuid(), nullable=True),
        sa.Column("watch_time_ms", sa.Integer(), nullable=True),
        sa.Column("completed", sa.Boolean(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('app_open', 'app_close', 'post_view')",
            name=op.f("ck_events_kind"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(user_id, device_id) >= 1", name=op.f("ck_events_viewer")
        ),
        sa.CheckConstraint(
            "CASE WHEN kind = 'post_view' "
            "THEN num_nonnulls(post_id, watch_time_ms, completed) = 3 "
            "AND session_id IS NULL "
            "ELSE session_id IS NOT NULL "
            "AND num_nonnulls(post_id, watch_time_ms, completed) = 0 END",
            name=op.f("ck_events_fields"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["platform.devices.id"],
            name=op.f("fk_events_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_events")),
        schema="platform",
    )
    for name, columns in (
        ("ix_events_kind_occurred_at", ["kind", "occurred_at"]),
        ("ix_events_user_id", ["user_id"]),
        ("ix_events_device_id", ["device_id"]),
    ):
        op.create_index(op.f(name), "events", columns, schema="platform")


def downgrade() -> None:
    op.drop_table("events", schema="platform")
