"""A spawner can ask for new voices (ADR 0036, contract 0.21.0): the `voices` phase and how many
times it may still be asked for.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-15 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0047"
down_revision: str | Sequence[str] | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASES = "'looks', 'finish', 'intro'"


def _phases(phases: str) -> None:
    op.drop_constraint(
        op.f("ck_spawns_queued_phase"), "spawns", schema="platform", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_spawns_queued_phase"),
        "spawns",
        f"queued_phase IS NULL OR queued_phase IN ({phases})",
        schema="platform",
    )


def upgrade() -> None:
    _phases(f"{PHASES}, 'voices'")
    op.add_column(
        "spawns",
        sa.Column(
            "voice_tries_left",
            sa.SmallInteger(),
            server_default="2",
            nullable=False,
        ),
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_spawns_voice_tries"),
        "spawns",
        "voice_tries_left >= 0",
        schema="platform",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_spawns_voice_tries"), "spawns", schema="platform", type_="check"
    )
    op.drop_column("spawns", "voice_tries_left", schema="platform")
    op.execute(
        "UPDATE platform.spawns SET queued_phase = NULL WHERE queued_phase = 'voices'"
    )
    _phases(PHASES)
