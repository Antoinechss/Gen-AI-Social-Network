"""The team can grant Sparks: a ledger line with the reason `grant`.

On the alpha people can't start a plan or buy Sparks themselves (API_SIMULATED_PURCHASES is
off): the admin tool grants them, with a reason, as `grant` lines of `platform.sparks_ledger`.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-13 23:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0044"
down_revision: str | Sequence[str] | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "platform"
NAME = "ck_sparks_ledger_reason"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "sparks_ledger", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        op.f(NAME),
        "sparks_ledger",
        "reason IN ('purchase', 'grant', 'nudge', 'photo', 'video')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM {SCHEMA}.sparks_ledger WHERE reason = 'grant'")
    op.drop_constraint(op.f(NAME), "sparks_ledger", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        op.f(NAME),
        "sparks_ledger",
        "reason IN ('purchase', 'nudge', 'photo', 'video')",
        schema=SCHEMA,
    )
