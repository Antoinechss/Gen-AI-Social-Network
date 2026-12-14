"""Music under every video (ADR 0046): a genial's pool of tracks and their retired windows, and
the `music` kind of media job (the music model's track).

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-14 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0045"
down_revision: str | Sequence[str] | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'image', 'video', 'voice', 'speech'"


def _kinds(table: str, schema: str, name: str, kinds: str) -> None:
    op.drop_constraint(op.f(name), table, schema=schema, type_="check")
    op.create_check_constraint(op.f(name), table, f"kind IN ({kinds})", schema=schema)


def upgrade() -> None:
    _kinds("media_jobs", "agent", "ck_media_jobs_kind", f"{KINDS}, 'music'")
    _kinds("spawn_jobs", "platform", "ck_spawn_jobs_kind", f"{KINDS}, 'music'")
    op.create_table(
        "music_tracks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("media_uri", sa.Text(), nullable=False),
        sa.Column("seconds", sa.Numeric(8, 2), nullable=False),
        sa.Column("bpm", sa.Numeric(6, 2), nullable=False),
        sa.Column("phase_s", sa.Numeric(7, 3), nullable=False),
        sa.Column("bar_db", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("mood", sa.String(length=16), nullable=False),
        sa.Column("family", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["persona_id"], ["agent.personas.id"],
            name=op.f("fk_music_tracks_persona_id_personas"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_music_tracks")),
        schema="agent",
    )  # fmt: skip
    op.create_index(
        op.f("ix_music_tracks_persona_id_created_at"),
        "music_tracks",
        ["persona_id", "created_at"],
        schema="agent",
    )
    op.create_table(
        "music_windows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("track_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("start_s", sa.Numeric(8, 3), nullable=False),
        sa.Column("length_s", sa.Numeric(8, 3), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("used_for", sa.Text(), nullable=True),
        sa.Column("mixed_uri", sa.Text(), nullable=True),
        sa.Column("master_uri", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("state IN ('used', 'failed')", name=op.f("ck_music_windows_state")),
        sa.ForeignKeyConstraint(
            ["persona_id"], ["agent.personas.id"],
            name=op.f("fk_music_windows_persona_id_personas"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["track_id"], ["agent.music_tracks.id"],
            name=op.f("fk_music_windows_track_id_music_tracks"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_music_windows")),
        sa.UniqueConstraint("track_id", "start_s", name=op.f("uq_music_windows_track_id_start_s")),
        schema="agent",
    )  # fmt: skip
    op.create_index(
        op.f("ix_music_windows_persona_id_created_at"),
        "music_windows",
        ["persona_id", "created_at"],
        schema="agent",
    )
    op.create_index(
        "uq_music_windows_used_for", "music_windows", ["persona_id", "used_for"], unique=True,
        schema="agent", postgresql_where=sa.text("state = 'used'"),
    )  # fmt: skip


def downgrade() -> None:
    op.drop_table("music_windows", schema="agent")
    op.drop_table("music_tracks", schema="agent")
    op.execute("DELETE FROM platform.spawn_jobs WHERE kind = 'music'")
    op.execute("DELETE FROM agent.media_jobs WHERE kind = 'music'")
    _kinds("spawn_jobs", "platform", "ck_spawn_jobs_kind", KINDS)
    _kinds("media_jobs", "agent", "ck_media_jobs_kind", KINDS)
