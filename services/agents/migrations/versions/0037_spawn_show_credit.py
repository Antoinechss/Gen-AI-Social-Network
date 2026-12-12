"""The spawn keeps the owner's credit choice until the genial is imported.

`show_credit` is a setting of the owner's, not part of the form the judge reads
(`SpawnForm`), so it has a column of its own (docs/plans/spawn-wiring.md, PR 6).

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-13 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0037"
down_revision: str | Sequence[str] | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "spawns",
        sa.Column(
            "show_credit", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_column("spawns", "show_credit", schema="platform")
