"""The map of genials: each one's pin, and its status line with the owner's approval.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-04 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_places",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("country", sa.Text(), nullable=False),
        sa.Column("country_name", sa.Text(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status_text", sa.Text(), nullable=True),
        sa.Column("status_story_version", sa.Integer(), nullable=True),
        sa.Column("status_written_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_text", sa.Text(), nullable=True),
        sa.Column("approved_story_version", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "country ~ '^[A-Z]{2}$'", name=op.f("ck_agent_places_country")
        ),
        sa.CheckConstraint(
            "char_length(status_text) BETWEEN 1 AND 90",
            name=op.f("ck_agent_places_status_length"),
        ),
        sa.CheckConstraint(
            "char_length(approved_text) BETWEEN 1 AND 90",
            name=op.f("ck_agent_places_approved_length"),
        ),
        sa.CheckConstraint(
            "num_nulls(status_text, status_story_version, status_written_at) IN (0, 3)",
            name=op.f("ck_agent_places_status"),
        ),
        sa.CheckConstraint(
            "num_nulls(approved_text, approved_story_version, approved_at) IN (0, 3)",
            name=op.f("ck_agent_places_approved"),
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_agent_places_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", name=op.f("pk_agent_places")),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("agent_places", schema="platform")
