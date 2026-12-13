"""The spawn kill switch, and since when a finishing spawn waits for room in the pool.

`platform.switches` is a table of named switches, one row each, read by the API and by
the agents' workers (docs/plans/spawn-wiring.md, PR 4). `spawns` is seeded OFF: nothing is
made until the owner switches it on.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-13 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0040"
down_revision: str | Sequence[str] | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    switches = op.create_table(
        "switches",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.Text(), server_default="", nullable=False),
        sa.Column("changed_by", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_switches")),
        schema="platform",
    )
    op.bulk_insert(
        switches,
        [
            {
                "name": "spawns",
                "enabled": False,
                "reason": "off until the owner switches it on",
                "changed_by": "migration 0040",
            }
        ],
    )
    op.add_column(
        "spawns",
        sa.Column("hold_waiting_since", sa.DateTime(timezone=True), nullable=True),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_column("spawns", "hold_waiting_since", schema="platform")
    op.drop_table("switches", schema="platform")
