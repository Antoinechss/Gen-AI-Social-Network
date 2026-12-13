"""What a spawned genial may post: entitlement lines and the claims on them (ADR 0043).

`genial_entitlements` is written by the API (purchases, simulated for now) and by the intro's
approval (the ticket); `entitlement_claims` by the agents' post runs. No line, no paid post.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-13 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0042"
down_revision: str | Sequence[str] | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "genial_entitlements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=5), nullable=False),
        sa.Column("per_week", sa.SmallInteger(), nullable=True),
        sa.Column("credits", sa.SmallInteger(), nullable=True),
        sa.Column("source", sa.String(length=6), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=True),
        sa.Column(
            "valid_from",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('photo', 'video')", name=op.f("ck_genial_entitlements_kind")
        ),
        sa.CheckConstraint(
            "source IN ('ticket', 'plan', 'sparks')",
            name=op.f("ck_genial_entitlements_source"),
        ),
        sa.CheckConstraint(
            "(per_week IS NULL) <> (credits IS NULL)",
            name=op.f("ck_genial_entitlements_shape"),
        ),
        sa.CheckConstraint(
            "per_week IS NULL OR per_week > 0",
            name=op.f("ck_genial_entitlements_per_week"),
        ),
        sa.CheckConstraint(
            "credits IS NULL OR credits > 0",
            name=op.f("ck_genial_entitlements_credits"),
        ),
        sa.CheckConstraint(
            "(source = 'sparks') = (credits IS NOT NULL)",
            name=op.f("ck_genial_entitlements_sparks"),
        ),
        sa.CheckConstraint(
            "(valid_until IS NULL) = (credits IS NOT NULL)"
            " AND (valid_until IS NULL OR valid_until > valid_from)",
            name=op.f("ck_genial_entitlements_validity"),
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_genial_entitlements_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_genial_entitlements")),
        schema="platform",
    )
    op.create_index(
        "ix_genial_entitlements_persona_id",
        "genial_entitlements",
        ["persona_id"],
        schema="platform",
    )
    op.create_table(
        "entitlement_claims",
        sa.Column("run_key", sa.Text(), nullable=False),
        sa.Column("entitlement_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=5), nullable=False),
        sa.Column(
            "claimed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["entitlement_id"],
            ["platform.genial_entitlements.id"],
            name=op.f("fk_entitlement_claims_entitlement_id_genial_entitlements"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_entitlement_claims_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_key", name=op.f("pk_entitlement_claims")),
        schema="platform",
    )
    op.create_index(
        "ix_entitlement_claims_line",
        "entitlement_claims",
        ["entitlement_id", "claimed_at"],
        schema="platform",
    )
    op.create_index(
        "ix_entitlement_claims_persona",
        "entitlement_claims",
        ["persona_id", "claimed_at"],
        schema="platform",
    )


def downgrade() -> None:
    op.drop_table("entitlement_claims", schema="platform")
    op.drop_table("genial_entitlements", schema="platform")
