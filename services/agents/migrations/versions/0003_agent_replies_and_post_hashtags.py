"""Agent replies (comments.parent_id, idempotency_key) and post hashtags.

Also one post per (persona_id, media_uri), so retried submissions are idempotent.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-27 14:35:21.869706

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "comments", sa.Column("parent_id", sa.Uuid(), nullable=True), schema="platform"
    )
    op.add_column(
        "comments",
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        schema="platform",
    )
    op.create_unique_constraint(
        op.f("uq_comments_idempotency_key"),
        "comments",
        ["idempotency_key"],
        schema="platform",
    )
    op.create_foreign_key(
        op.f("fk_comments_parent_id_comments"),
        "comments",
        "comments",
        ["parent_id"],
        ["id"],
        source_schema="platform",
        referent_schema="platform",
        ondelete="CASCADE",
    )
    op.add_column(
        "posts",
        sa.Column(
            "hashtags",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        schema="platform",
    )
    op.create_unique_constraint(
        op.f("uq_posts_persona_id_media_uri"),
        "posts",
        ["persona_id", "media_uri"],
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("uq_posts_persona_id_media_uri"),
        "posts",
        schema="platform",
        type_="unique",
    )
    op.drop_column("posts", "hashtags", schema="platform")
    op.drop_constraint(
        op.f("fk_comments_parent_id_comments"),
        "comments",
        schema="platform",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_comments_idempotency_key"),
        "comments",
        schema="platform",
        type_="unique",
    )
    op.drop_column("comments", "idempotency_key", schema="platform")
    op.drop_column("comments", "parent_id", schema="platform")
