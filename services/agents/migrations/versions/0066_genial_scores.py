"""Genials' popularity scores, and the devices accounts sign in on (ADR 0073, 0.32.0).

`platform.genial_scores`: one row per genial and hour, written by services/api every hour,
read by its popularity endpoints and the admin. The engine never reads it. A row goes with
its genial.
`platform.account_devices`: which device an account signed in on, first and last time, so
the score can leave out accounts seen on the owner's devices. Erased with the account or
the device, and after 12 months without a sign-in there.

Revision ID: 0066
Revises: 0065
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0066"
down_revision: str | Sequence[str] | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "genial_scores",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("hour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("exact", sa.Float(), nullable=False),
        sa.Column("raw", sa.Float(), nullable=False),
        sa.Column("reach", sa.Float(), nullable=False),
        sa.Column("engagement", sa.Float(), nullable=False),
        sa.Column("momentum", sa.Float(), nullable=False),
        sa.Column("activity", sa.Float(), nullable=False),
        sa.Column("viewers", sa.Float(), nullable=False),
        sa.Column("weighted", sa.Float(), nullable=False),
        sa.Column("this_week", sa.Float(), nullable=False),
        sa.Column("last_week", sa.Float(), nullable=False),
        sa.Column("active_days", sa.SmallInteger(), nullable=False),
        sa.Column(
            "excluded",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "score BETWEEN 0 AND 100", name=op.f("ck_genial_scores_score")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_genial_scores_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", "hour", name=op.f("pk_genial_scores")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_genial_scores_hour_exact"),
        "genial_scores",
        ["hour", "exact"],
        schema="platform",
    )
    op.create_table(
        "account_devices",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["platform.devices.id"],
            name=op.f("fk_account_devices_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_account_devices_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "device_id", name=op.f("pk_account_devices")
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_account_devices_device_id"),
        "account_devices",
        ["device_id"],
        schema="platform",
    )
    op.create_index(
        op.f("ix_account_devices_last_seen_at"),
        "account_devices",
        ["last_seen_at"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("account_devices", schema="platform")
    op.drop_table("genial_scores", schema="platform")
