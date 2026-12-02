"""Speech jobs: text-to-speech calls are saved like any other paid media job.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-02 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_media_jobs_kind"


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f(NAME), "media_jobs", schema="agent", type_="check")
    op.create_check_constraint(
        op.f(NAME),
        "media_jobs",
        "kind IN ('image', 'video', 'voice', 'speech')",
        schema="agent",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM agent.media_jobs WHERE kind = 'speech'")
    op.drop_constraint(op.f(NAME), "media_jobs", schema="agent", type_="check")
    op.create_check_constraint(
        op.f(NAME),
        "media_jobs",
        "kind IN ('image', 'video', 'voice')",
        schema="agent",
    )
