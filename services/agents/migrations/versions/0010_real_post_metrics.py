"""Real post metrics: watch time, completion, and one snapshot per capture.

Until now only dev/seed.py wrote snapshots, so those of its posts are marked as seeded
and these posts keep them. Upgrading fails (changing nothing) if a post has two
snapshots with the same captured_at; delete one first.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-29 20:32:01.759271

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "post_metrics",
        sa.Column("avg_watch_time_s", sa.Float(), nullable=True),
        schema="platform",
    )
    op.add_column(
        "post_metrics",
        sa.Column("completion_rate", sa.Float(), nullable=True),
        schema="platform",
    )
    op.add_column(
        "post_metrics",
        sa.Column(
            "seeded", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_post_metrics_avg_watch_time_s_non_negative"),
        "post_metrics",
        "avg_watch_time_s >= 0",
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_post_metrics_completion_rate"),
        "post_metrics",
        "completion_rate BETWEEN 0 AND 1",
        schema="platform",
    )
    op.execute(
        "UPDATE platform.post_metrics m SET seeded = true FROM platform.posts p "
        "WHERE p.id = m.post_id AND starts_with(p.media_uri, 'fake://media/seed-')"
    )
    op.drop_index(
        op.f("ix_post_metrics_post_id_captured_at"),
        table_name="post_metrics",
        schema="platform",
    )
    op.create_unique_constraint(
        op.f("uq_post_metrics_post_id_captured_at"),
        "post_metrics",
        ["post_id", "captured_at"],
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("uq_post_metrics_post_id_captured_at"),
        "post_metrics",
        schema="platform",
        type_="unique",
    )
    op.create_index(
        op.f("ix_post_metrics_post_id_captured_at"),
        "post_metrics",
        ["post_id", "captured_at"],
        unique=False,
        schema="platform",
    )
    op.drop_constraint(
        op.f("ck_post_metrics_completion_rate"),
        "post_metrics",
        schema="platform",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_post_metrics_avg_watch_time_s_non_negative"),
        "post_metrics",
        schema="platform",
        type_="check",
    )
    op.drop_column("post_metrics", "seeded", schema="platform")
    op.drop_column("post_metrics", "completion_rate", schema="platform")
    op.drop_column("post_metrics", "avg_watch_time_s", schema="platform")
