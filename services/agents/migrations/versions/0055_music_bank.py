"""The music bank (ADR 0057): real tracks by mood, and the videos that used them.

Revision ID: 0055
Revises: 0054
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0055"
down_revision: str | Sequence[str] | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "music_bank",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("mood", sa.String(length=16), nullable=False),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("media_uri", sa.Text(), nullable=False),
        sa.Column("seconds", sa.Numeric(8, 2), nullable=False),
        sa.Column("bpm", sa.Numeric(6, 2), nullable=False),
        sa.Column("phase_s", sa.Numeric(7, 3), nullable=False),
        sa.Column("lufs", sa.Numeric(6, 2), nullable=False),
        sa.Column("true_peak_db", sa.Numeric(6, 2), nullable=False),
        sa.Column("bar_db", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("strong", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("starts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_music_bank")),
        sa.UniqueConstraint("sha256", name=op.f("uq_music_bank_sha256")),
        schema="agent",
    )  # fmt: skip
    op.create_index(op.f("ix_music_bank_mood"), "music_bank", ["mood"], schema="agent")
    op.create_table(
        "music_bank_uses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("track_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("used_for", sa.Text(), nullable=False),
        sa.Column("start_s", sa.Numeric(8, 3), nullable=False),
        sa.Column("mixed_uri", sa.Text(), nullable=True),
        sa.Column("master_uri", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["track_id"], ["agent.music_bank.id"],
            name=op.f("fk_music_bank_uses_track_id_music_bank"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_music_bank_uses")),
        sa.UniqueConstraint("persona_id", "used_for", name=op.f("uq_music_bank_uses_persona_id_used_for")),
        schema="agent",
    )  # fmt: skip
    op.create_index(
        op.f("ix_music_bank_uses_persona_id_created_at"),
        "music_bank_uses", ["persona_id", "created_at"], schema="agent",
    )  # fmt: skip
    op.create_index(
        op.f("ix_music_bank_uses_created_at"),
        "music_bank_uses",
        ["created_at"],
        schema="agent",
    )


def downgrade() -> None:
    op.drop_table("music_bank_uses", schema="agent")
    op.drop_table("music_bank", schema="agent")
