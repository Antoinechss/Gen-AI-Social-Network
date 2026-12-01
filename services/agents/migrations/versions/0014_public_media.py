"""The files in the public bucket, for the API to link to.

Not backfilled: the media sync lists the files of published posts once it has copied
them there (see docs/runbooks/media.md).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-01 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "public_media",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("aspect_ratio", sa.Text(), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "aspect_ratio IN ('1:1', '4:5', '9:16', '16:9')",
            name=op.f("ck_public_media_aspect_ratio"),
        ),
        sa.CheckConstraint(
            "(duration_s IS NOT NULL) = (name LIKE '%.mp4')",
            name=op.f("ck_public_media_duration_s"),
        ),
        sa.CheckConstraint(
            "duration_s > 0", name=op.f("ck_public_media_duration_s_positive")
        ),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_public_media")),
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("public_media", schema="platform")
