"""Videos encoded once for phones (ADR 0057): the original, the encoded file, the sizes.

Revision ID: 0056
Revises: 0055
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0056"
down_revision: str | Sequence[str] | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_encodes",
        sa.Column("original_uri", sa.Text(), nullable=False),
        sa.Column("encoded_uri", sa.Text(), nullable=False),
        sa.Column("bytes_before", sa.BigInteger(), nullable=False),
        sa.Column("bytes_after", sa.BigInteger(), nullable=False),
        sa.Column("ssim", sa.Numeric(5, 4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("original_uri", name=op.f("pk_video_encodes")),
        sa.UniqueConstraint("encoded_uri", name=op.f("uq_video_encodes_encoded_uri")),
        schema="agent",
    )  # fmt: skip


def downgrade() -> None:
    op.drop_table("video_encodes", schema="agent")
