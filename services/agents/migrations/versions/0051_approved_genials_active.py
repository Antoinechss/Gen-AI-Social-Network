"""The approved spawned genials say "active" in their persona file too.

The intro approval set `agent.personas.status` to active but left `data.core.status` (what `get`
loads) "paused": the model read "paused" in the persona definition, and the reply and reflection
schedules were created paused. Data only; no schema change. Run `sync_schedules --apply` after it
to unpause their schedules.

Revision ID: 0051
Revises: 0050
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0051"
down_revision: str | Sequence[str] | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE agent.personas
        SET data = jsonb_set(data, '{core,status}', '"active"'::jsonb), updated_at = now()
        WHERE owner_user_id IS NOT NULL
          AND published_at IS NOT NULL
          AND status = 'active'
          AND data -> 'core' ->> 'status' = 'paused'
        """
    )


def downgrade() -> None:
    """Nothing to undo: the old value was the bug."""
