"""The tables of spawning a genial: the spawn, its looks and voices, attempts, ticket history,
the voice approval and the paid jobs (docs/plans/spawn-wiring.md, PR 2).

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-13 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0036"
down_revision: str | Sequence[str] | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "platform"
STATUSES = "'creating', 'looks_ready', 'spawning', 'spawned', 'failed', 'expired'"
STEPS = (
    "'queued', 'writing_profile', 'drawing_looks', 'making_voices', "
    "'drawing_angles', 'setting_up', 'paused'"
)
FAILURES = "'looks_failed', 'provider_error', 'timed_out', 'busy', 'cancelled'"
TICKETS = "'held', 'consumed', 'released', 'refunded'"
PHASES = "'looks', 'finish', 'intro'"
INTROS = "'pending', 'making', 'in_review', 'remake', 'approved', 'rejected'"
JOB_KINDS = "'image', 'video', 'voice', 'speech'"
JOB_STATUSES = "'sending', 'sent', 'generated', 'stored', 'failed', 'moderated'"


def _created_at(name: str = "created_at") -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _fk(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    """`target` is `schema.table`: the column it points at is always `id`."""
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.id"],
        name=op.f(f"fk_{table}_{column}_{target.split('.')[1]}"),
        ondelete=ondelete,
    )


def upgrade() -> None:
    op.create_table(
        "spawns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(16), server_default="creating", nullable=False),
        sa.Column("step", sa.String(16), server_default="queued", nullable=True),
        sa.Column("failure_reason", sa.String(16), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("form", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("form_blanked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verdict", sa.String(8), nullable=False),
        sa.Column("judged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("handle", sa.String(30), nullable=True),
        sa.Column("tries_used", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("tries_max", sa.SmallInteger(), server_default="3", nullable=False),
        sa.Column("chosen_look_id", sa.Uuid(), nullable=True),
        sa.Column("chosen_voice_id", sa.Uuid(), nullable=True),
        sa.Column("ticket", sa.String(8), server_default="held", nullable=False),
        sa.Column(
            "extra_cap_usd", sa.Numeric(8, 4), server_default="0", nullable=False
        ),
        sa.Column("persona_id", sa.Uuid(), nullable=True),
        sa.Column("intro_status", sa.String(10), nullable=True),
        sa.Column(
            "intro_remakes_left", sa.SmallInteger(), server_default="1", nullable=False
        ),
        sa.Column("queued_phase", sa.String(8), server_default="looks", nullable=True),
        sa.Column("phase_seq", sa.Integer(), server_default="0", nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _created_at("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawns")),
        sa.UniqueConstraint("handle", name=op.f("uq_spawns_handle")),
        _fk("spawns", "user_id", "platform.users", "CASCADE"),
        _fk("spawns", "persona_id", "agent.personas", "SET NULL"),
        _ck("spawns", "status", f"status IN ({STATUSES})"),
        _ck("spawns", "step", f"step IS NULL OR step IN ({STEPS})"),
        _ck(
            "spawns",
            "failure_reason",
            f"failure_reason IS NULL OR failure_reason IN ({FAILURES})",
        ),
        _ck("spawns", "failure", "(status = 'failed') = (failure_reason IS NOT NULL)"),
        _ck("spawns", "expiry", "(status = 'looks_ready') = (expires_at IS NOT NULL)"),
        _ck("spawns", "ticket", f"ticket IN ({TICKETS})"),
        _ck("spawns", "verdict", "verdict IN ('publish')"),
        _ck(
            "spawns",
            "queued_phase",
            f"queued_phase IS NULL OR queued_phase IN ({PHASES})",
        ),
        _ck(
            "spawns",
            "intro_status",
            f"intro_status IS NULL OR intro_status IN ({INTROS})",
        ),
        _ck("spawns", "tries", "tries_used BETWEEN 0 AND tries_max"),
        _ck("spawns", "tries_max", "tries_max >= 1"),
        _ck("spawns", "remakes", "intro_remakes_left BETWEEN 0 AND 1"),
        _ck("spawns", "extra_cap", "extra_cap_usd >= 0"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_spawns_one_active",
        "spawns",
        ["user_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status IN ('creating', 'looks_ready', 'spawning')"),
    )
    op.create_index(
        "uq_spawns_idempotency",
        "spawns",
        ["user_id", "idempotency_key"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_spawns_queued",
        "spawns",
        ["queued_phase", "claimed_at"],
        schema=SCHEMA,
        postgresql_where=sa.text("queued_phase IS NOT NULL"),
    )
    op.create_index(
        op.f("ix_spawns_status_updated_at"),
        "spawns",
        ["status", "updated_at"],
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawns_user_id_created_at"),
        "spawns",
        ["user_id", "created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "spawn_looks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("spawn_id", sa.Uuid(), nullable=False),
        sa.Column("set_number", sa.SmallInteger(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("media_uri", sa.Text(), nullable=False),
        sa.Column("passed_check", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("current", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawn_looks")),
        sa.UniqueConstraint(
            "spawn_id",
            "set_number",
            "position",
            name=op.f("uq_spawn_looks_spawn_id_set_number_position"),
        ),
        _fk("spawn_looks", "spawn_id", "platform.spawns", "CASCADE"),
        _ck("spawn_looks", "place", "set_number >= 1 AND position BETWEEN 1 AND 3"),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawn_looks_spawn_id"), "spawn_looks", ["spawn_id"], schema=SCHEMA
    )

    op.create_table(
        "spawn_voices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("spawn_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("media_uri", sa.Text(), nullable=False),
        sa.Column("seconds", sa.Numeric(6, 1), nullable=False),
        sa.Column("clip_sha256", sa.String(64), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawn_voices")),
        sa.UniqueConstraint(
            "spawn_id", "position", name=op.f("uq_spawn_voices_spawn_id_position")
        ),
        _fk("spawn_voices", "spawn_id", "platform.spawns", "CASCADE"),
        _ck("spawn_voices", "place", "position BETWEEN 1 AND 5"),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawn_voices_spawn_id"), "spawn_voices", ["spawn_id"], schema=SCHEMA
    )

    op.create_foreign_key(
        op.f("fk_spawns_chosen_look_id_spawn_looks"),
        "spawns",
        "spawn_looks",
        ["chosen_look_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_spawns_chosen_voice_id_spawn_voices"),
        "spawns",
        "spawn_voices",
        ["chosen_voice_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="SET NULL",
    )

    op.create_table(
        "spawn_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("spawn_id", sa.Uuid(), nullable=True),
        sa.Column("blocked", sa.Boolean(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawn_attempts")),
        _fk("spawn_attempts", "user_id", "platform.users", "CASCADE"),
        _fk("spawn_attempts", "spawn_id", "platform.spawns", "SET NULL"),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawn_attempts_user_id_created_at"),
        "spawn_attempts",
        ["user_id", "created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "spawn_ticket_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("spawn_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawn_ticket_events")),
        _fk("spawn_ticket_events", "spawn_id", "platform.spawns", "CASCADE"),
        _ck("spawn_ticket_events", "state", f"state IN ({TICKETS})"),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawn_ticket_events_spawn_id_created_at"),
        "spawn_ticket_events",
        ["spawn_id", "created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "spawn_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("spawn_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("clip_sha256", sa.String(64), nullable=False),
        _created_at("approved_at"),
        sa.Column("call_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spawn_approvals")),
        _fk("spawn_approvals", "spawn_id", "platform.spawns", "CASCADE"),
        _fk("spawn_approvals", "user_id", "platform.users", "CASCADE"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_spawn_approvals_unused",
        "spawn_approvals",
        ["spawn_id", "provider", "clip_sha256"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("call_id IS NULL"),
    )

    op.create_table(
        "spawn_jobs",
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("spawn_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "ref",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("reported_usd", sa.Numeric(16, 10), nullable=True),
        sa.Column("media_uri", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("can_retry", sa.Boolean(), server_default="false", nullable=False),
        sa.PrimaryKeyConstraint("call_id", name=op.f("pk_spawn_jobs")),
        _fk("spawn_jobs", "spawn_id", "platform.spawns", "CASCADE"),
        _ck("spawn_jobs", "kind", f"kind IN ({JOB_KINDS})"),
        _ck("spawn_jobs", "status", f"status IN ({JOB_STATUSES})"),
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawn_jobs_key_started_at"),
        "spawn_jobs",
        ["key", "started_at"],
        schema=SCHEMA,
    )
    op.create_index(
        op.f("ix_spawn_jobs_spawn_id"), "spawn_jobs", ["spawn_id"], schema=SCHEMA
    )

    op.create_table(
        "spawn_media_voices",
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("clip_sha256", sa.String(64), nullable=False),
        sa.Column("voice_id", sa.Text(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint(
            "provider", "clip_sha256", name=op.f("pk_spawn_media_voices")
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("spawn_media_voices", schema=SCHEMA)
    op.drop_table("spawn_jobs", schema=SCHEMA)
    op.drop_table("spawn_approvals", schema=SCHEMA)
    op.drop_table("spawn_ticket_events", schema=SCHEMA)
    op.drop_table("spawn_attempts", schema=SCHEMA)
    op.drop_constraint(
        op.f("fk_spawns_chosen_voice_id_spawn_voices"),
        "spawns",
        schema=SCHEMA,
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_spawns_chosen_look_id_spawn_looks"),
        "spawns",
        schema=SCHEMA,
        type_="foreignkey",
    )
    op.drop_table("spawn_voices", schema=SCHEMA)
    op.drop_table("spawn_looks", schema=SCHEMA)
    op.drop_table("spawns", schema=SCHEMA)
