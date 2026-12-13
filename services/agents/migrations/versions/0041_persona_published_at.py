"""When a genial became public: a spawned genial is hidden until its owner approves its intro.

`published_at` is the time a genial became visible. Every genial that exists now is visible
(the column defaults to now(), so the rows of today and a house genial that `personas sync`
adds later are public at once); the spawn import inserts NULL, and the approval of the
intro sets it (docs/plans/spawn-wiring.md, PR 5).

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-13 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0041"
down_revision: str | Sequence[str] | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "personas",
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        schema="agent",
    )
    # The genials that exist became visible when they were made.
    op.execute("UPDATE agent.personas SET published_at = created_at")


def downgrade() -> None:
    op.drop_column("personas", "published_at", schema="agent")
