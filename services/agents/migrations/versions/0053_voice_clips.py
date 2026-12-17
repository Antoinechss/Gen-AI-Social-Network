"""A spawn's voice from a video clip (ADR 0051): platform.spawns.voice_kind, and a
clip's video and whether it can be kept on platform.spawn_voices.

Revision ID: 0053
Revises: 0052
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0053"
down_revision: str | Sequence[str] | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "spawns",
        sa.Column("voice_kind", sa.String(8), server_default="samples", nullable=False),
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_spawns_voice_kind"),
        "spawns",
        "voice_kind IN ('samples', 'clip')",
        schema="platform",
    )
    op.add_column("spawn_voices", sa.Column("video_uri", sa.Text()), schema="platform")
    op.add_column(
        "spawn_voices",
        sa.Column("keepable", sa.Boolean(), server_default="true", nullable=False),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_column("spawn_voices", "keepable", schema="platform")
    op.drop_column("spawn_voices", "video_uri", schema="platform")
    op.drop_constraint(
        op.f("ck_spawns_voice_kind"), "spawns", type_="check", schema="platform"
    )
    op.drop_column("spawns", "voice_kind", schema="platform")
