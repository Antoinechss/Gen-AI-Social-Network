"""Where a nudge has got to (contract 0.30.0).

`stage` and `run_key` are written by the agents while a post run holds the nudge; `post_id`
when the post that followed it is published. `used_at` still says it was posted, so rows
written before this, and code that predates it, need nothing.

Revision ID: 0064
Revises: 0063
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0064"
down_revision: str | Sequence[str] | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "genial_nudges",
        sa.Column("stage", sa.String(8), nullable=True),
        schema="platform",
    )
    op.add_column(
        "genial_nudges",
        sa.Column("run_key", sa.Text(), nullable=True),
        schema="platform",
    )
    op.add_column(
        "genial_nudges",
        sa.Column("post_id", sa.Uuid(), nullable=True),
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_genial_nudges_stage"),
        "genial_nudges",
        "stage IN ('taken', 'filming')",
        schema="platform",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_genial_nudges_stage"), "genial_nudges", schema="platform"
    )
    for column in ("post_id", "run_key", "stage"):
        op.drop_column("genial_nudges", column, schema="platform")
