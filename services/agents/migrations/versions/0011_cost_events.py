"""Cost ledger: agent.cost_events replaces agent.llm_spend.

Rows are moved, so upgrading doesn't reset today's budgets. llm_spend was in euros and
the rate used isn't stored: amounts are kept as they are, i.e. at the default rate of
EUR 1 for $1. Downgrading moves real events back, also as they are, and loses what
llm_spend can't hold (units, outcomes, demo events...).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-29 21:17:25.200934

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "cost_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("tier", sa.Text(), nullable=True),
        sa.Column("persona_id", sa.Uuid(), nullable=True),
        sa.Column("workflow_id", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Text(), nullable=True),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column(
            "units",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("cost_usd", sa.Numeric(precision=16, scale=10), nullable=False),
        sa.Column("computed_usd", sa.Numeric(precision=16, scale=10), nullable=True),
        sa.Column("reported_usd", sa.Numeric(precision=16, scale=10), nullable=True),
        sa.Column("price_date", sa.Date(), nullable=True),
        sa.Column(
            "mismatch", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("langfuse_trace_id", sa.Text(), nullable=True),
        sa.Column(
            "demo", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.CheckConstraint(
            "category IN ('llm', 'embedding', 'image', 'video')",
            name=op.f("ck_cost_events_category"),
        ),
        sa.CheckConstraint(
            "outcome IN ('published', 'rejected', 'dropped', 'failed')",
            name=op.f("ck_cost_events_outcome"),
        ),
        sa.CheckConstraint(
            "cost_usd >= 0", name=op.f("ck_cost_events_cost_usd_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_cost_events_persona_id_personas"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_events")),
        schema="agent",
    )
    op.create_index(
        op.f("ix_cost_events_persona_id_ts"),
        "cost_events",
        ["persona_id", "ts"],
        unique=False,
        schema="agent",
    )
    op.create_index(
        op.f("ix_cost_events_ts"), "cost_events", ["ts"], unique=False, schema="agent"
    )
    op.create_index(
        op.f("ix_cost_events_workflow_id_run_id"),
        "cost_events",
        ["workflow_id", "run_id"],
        unique=False,
        schema="agent",
    )
    op.execute(
        "INSERT INTO agent.cost_events (id, ts, category, provider, model, "
        "persona_id, step, cost_usd, settled_at) "
        "SELECT id, created_at, "
        "CASE WHEN step = 'Embed' THEN 'embedding' ELSE 'llm' END, "
        "split_part(model, '/', 1), substr(model, strpos(model, '/') + 1), "
        "persona_id, step, amount_eur, settled_at FROM agent.llm_spend"
    )
    op.drop_index(
        op.f("ix_llm_spend_day_persona_id"), table_name="llm_spend", schema="agent"
    )
    op.drop_table("llm_spend", schema="agent")


def downgrade() -> None:
    """Downgrade schema."""
    op.create_table(
        "llm_spend",
        sa.Column("id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("day", sa.DATE(), autoincrement=False, nullable=False),
        sa.Column("persona_id", sa.UUID(), autoincrement=False, nullable=True),
        sa.Column("step", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column("model", sa.TEXT(), autoincrement=False, nullable=False),
        sa.Column(
            "amount_eur",
            sa.NUMERIC(precision=16, scale=10),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "settled_at",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=True,
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount_eur >= 0", name=op.f("ck_llm_spend_amount_eur_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_llm_spend_persona_id_personas"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_spend")),
        schema="agent",
    )
    op.create_index(
        op.f("ix_llm_spend_day_persona_id"),
        "llm_spend",
        ["day", "persona_id"],
        unique=False,
        schema="agent",
    )
    op.execute(
        "INSERT INTO agent.llm_spend (id, day, persona_id, step, model, amount_eur, "
        "settled_at, created_at) "
        "SELECT id, (ts AT TIME ZONE 'UTC')::date, persona_id, step, "
        "provider || '/' || model, cost_usd, settled_at, ts "
        "FROM agent.cost_events WHERE NOT demo"
    )
    op.drop_index(
        op.f("ix_cost_events_workflow_id_run_id"),
        table_name="cost_events",
        schema="agent",
    )
    op.drop_index(op.f("ix_cost_events_ts"), table_name="cost_events", schema="agent")
    op.drop_index(
        op.f("ix_cost_events_persona_id_ts"), table_name="cost_events", schema="agent"
    )
    op.drop_table("cost_events", schema="agent")
