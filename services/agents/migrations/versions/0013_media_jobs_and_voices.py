"""Media jobs and voices.

media_jobs saves each paid media job before it's sent, so that a retry never pays twice.
media_voices caches the voice ids that providers make from our clips.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-30 19:18:25.808184

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "media_voices",
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("clip_sha256", sa.String(length=64), nullable=False),
        sa.Column("voice_id", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "provider", "clip_sha256", name=op.f("pk_media_voices")
        ),
        schema="agent",
    )
    op.create_table(
        "media_jobs",
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "ref",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("reported_usd", sa.Numeric(precision=16, scale=10), nullable=True),
        sa.Column("media_uri", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "can_retry", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('image', 'video', 'voice')", name=op.f("ck_media_jobs_kind")
        ),
        sa.CheckConstraint(
            "status IN ('sending', 'sent', 'generated', 'stored', 'failed', 'moderated')",
            name=op.f("ck_media_jobs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_media_jobs_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("call_id", name=op.f("pk_media_jobs")),
        schema="agent",
    )
    op.create_index(
        op.f("ix_media_jobs_key_started_at"),
        "media_jobs",
        ["key", "started_at"],
        unique=False,
        schema="agent",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        op.f("ix_media_jobs_key_started_at"), table_name="media_jobs", schema="agent"
    )
    op.drop_table("media_jobs", schema="agent")
    op.drop_table("media_voices", schema="agent")
