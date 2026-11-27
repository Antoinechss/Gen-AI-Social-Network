"""Enable pgvector and create the platform and agent schemas.

Revision ID: 0001
Revises:
Create Date: 2026-11-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE SCHEMA IF NOT EXISTS platform")
    op.execute("CREATE SCHEMA IF NOT EXISTS agent")


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS agent")
    op.execute("DROP SCHEMA IF EXISTS platform")
    op.execute("DROP EXTENSION IF EXISTS vector")
