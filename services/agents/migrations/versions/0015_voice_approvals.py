"""Voice approvals.

voice_approvals logs the owner's approvals to create a persona's voice, a paid call.

Revision ID: 0015
Revises: 0013
Create Date: 2026-12-01 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "voice_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("clip_sha256", sa.String(length=64), nullable=False),
        sa.Column("approved_by", sa.Text(), nullable=False),
        sa.Column(
            "approved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("call_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "approved_by <> ''", name=op.f("ck_voice_approvals_approved_by")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_voice_approvals_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voice_approvals")),
        schema="agent",
    )
    op.create_index(
        "uq_voice_approvals_unused",
        "voice_approvals",
        ["persona_id", "provider", "clip_sha256"],
        unique=True,
        schema="agent",
        postgresql_where=sa.text("call_id IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "uq_voice_approvals_unused", table_name="voice_approvals", schema="agent"
    )
    op.drop_table("voice_approvals", schema="agent")
