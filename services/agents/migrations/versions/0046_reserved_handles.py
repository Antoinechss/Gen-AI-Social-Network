"""Reserved handles: the handles of purged genials, which nobody can take (ADR 0047).

ADR 0035 kept an archived genial's handle taken because its row stayed. A purged genial has
no row, so its handle is kept here instead: sign-up and username changes (services/api) and
new spawns (services/agents) refuse it.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-14 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0046"
down_revision: str | Sequence[str] | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "platform"


def upgrade() -> None:
    op.create_table(
        "reserved_handles",
        sa.Column("handle", sa.String(30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "reserved_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("handle", name=op.f("pk_reserved_handles")),
        sa.CheckConstraint(r"reason ~ '\S'", name=op.f("ck_reserved_handles_reason")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("reserved_handles", schema=SCHEMA)
