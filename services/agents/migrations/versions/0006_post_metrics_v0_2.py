"""Post metrics v0.2: reposts removed (not a feature); dislikes and saves added.

New counters are non-negative and default to 0, so existing snapshots read as 0.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-27 15:19:52.446382

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(
        op.f("ck_post_metrics_reposts_non_negative"),
        "post_metrics",
        schema="platform",
        type_="check",
    )
    op.drop_column("post_metrics", "reposts", schema="platform")
    for column in ("dislikes", "saves"):
        op.add_column(
            "post_metrics",
            sa.Column(
                column, sa.Integer(), server_default=sa.text("0"), nullable=False
            ),
            schema="platform",
        )
        op.create_check_constraint(
            op.f(f"ck_post_metrics_{column}_non_negative"),
            "post_metrics",
            f"{column} >= 0",
            schema="platform",
        )


def downgrade() -> None:
    """Downgrade schema. Restored reposts read as 0."""
    for column in ("saves", "dislikes"):
        op.drop_constraint(
            op.f(f"ck_post_metrics_{column}_non_negative"),
            "post_metrics",
            schema="platform",
            type_="check",
        )
        op.drop_column("post_metrics", column, schema="platform")
    op.add_column(
        "post_metrics",
        sa.Column("reposts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        schema="platform",
    )
    # 0002 had no server default; it was only needed to fill existing rows.
    op.alter_column("post_metrics", "reposts", server_default=None, schema="platform")
    op.create_check_constraint(
        op.f("ck_post_metrics_reposts_non_negative"),
        "post_metrics",
        "reposts >= 0",
        schema="platform",
    )
