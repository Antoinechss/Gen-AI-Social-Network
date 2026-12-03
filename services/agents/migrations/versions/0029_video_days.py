"""The shared video calendar, and photo posts of several images (ADR 0028).

Revision ID: 0029
Revises: 0027
Create Date: 2026-12-03 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0029"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_video_days_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("day", "persona_id", name=op.f("pk_video_days")),
        schema="agent",
    )
    for column in ("more_media_uris", "image_alts"):
        op.add_column(
            "posts",
            sa.Column(
                column,
                postgresql.ARRAY(sa.Text()),
                server_default=sa.text("'{}'"),
                nullable=False,
            ),
            schema="platform",
        )
    op.create_check_constraint(
        op.f("ck_posts_slides"),
        "posts",
        "cardinality(more_media_uris) <= 3 "
        "AND (format = 'image' OR cardinality(more_media_uris) = 0)",
        schema="platform",
    )
    for column in ("width", "height"):
        op.add_column(
            "public_media", sa.Column(column, sa.Integer()), schema="platform"
        )


def downgrade() -> None:
    for column in ("width", "height"):
        op.drop_column("public_media", column, schema="platform")
    op.drop_constraint(op.f("ck_posts_slides"), "posts", schema="platform")
    for column in ("image_alts", "more_media_uris"):
        op.drop_column("posts", column, schema="platform")
    op.drop_table("video_days", schema="agent")
