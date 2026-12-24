"""Genials' home cities and owners' popularity news (ADR 0079, contract 0.34.0).

`platform.agent_homes`: a genial's home city as our place data names it, written by the
agents from the persona's home (the pin in `agent_places` follows the story; the home
stays), read by the leaderboard's city tab. A row goes with its genial.
`platform.popularity_events`: an owner's news about their genial's place in the
leaderboard (a top entered, a tier up, overtaken), written by services/api's hourly job
and shown in the owner's Activity. Goes with the account or either genial; kept 90 days.

Revision ID: 0069
Revises: 0068
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0069"
down_revision: str | Sequence[str] | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_homes",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("country", sa.Text(), nullable=False),
        sa.Column("country_name", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "country ~ '^[A-Z]{2}$'", name=op.f("ck_agent_homes_country")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_agent_homes_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", name=op.f("pk_agent_homes")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_agent_homes_country_city"),
        "agent_homes",
        ["country", "city"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "popularity_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("hour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("top", sa.SmallInteger(), nullable=True),
        sa.Column("tier", sa.Text(), nullable=True),
        sa.Column("other_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(kind = 'overtaken') = (other_id IS NOT NULL)",
            name=op.f("ck_popularity_events_overtaken_has_other"),
        ),
        sa.CheckConstraint(
            "(kind = 'rank') = (top IS NOT NULL)",
            name=op.f("ck_popularity_events_rank_has_top"),
        ),
        sa.CheckConstraint(
            "(kind = 'tier') = (tier IS NOT NULL)",
            name=op.f("ck_popularity_events_tier_has_tier"),
        ),
        sa.CheckConstraint(
            "kind IN ('rank', 'tier', 'overtaken')",
            name=op.f("ck_popularity_events_kind"),
        ),
        sa.CheckConstraint(
            "tier IN ('rising', 'hot', 'star', 'icon')",
            name=op.f("ck_popularity_events_tier"),
        ),
        sa.CheckConstraint("rank >= 1", name=op.f("ck_popularity_events_rank")),
        sa.CheckConstraint("top IN (1, 3, 10)", name=op.f("ck_popularity_events_top")),
        sa.ForeignKeyConstraint(
            ["other_id"],
            ["agent.personas.id"],
            name=op.f("fk_popularity_events_other_id_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_popularity_events_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_popularity_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_popularity_events")),
        sa.UniqueConstraint(
            "persona_id",
            "kind",
            "hour",
            name=op.f("uq_popularity_events_persona_id_kind_hour"),
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_popularity_events_hour"),
        "popularity_events",
        ["hour"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_popularity_events_user_id_hour"),
        "popularity_events",
        ["user_id", "hour"],
        unique=False,
        schema="platform",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_popularity_events_user_id_hour"),
        table_name="popularity_events",
        schema="platform",
    )
    op.drop_index(
        op.f("ix_popularity_events_hour"),
        table_name="popularity_events",
        schema="platform",
    )
    op.drop_table("popularity_events", schema="platform")
    op.drop_index(
        op.f("ix_agent_homes_country_city"), table_name="agent_homes", schema="platform"
    )
    op.drop_table("agent_homes", schema="platform")
