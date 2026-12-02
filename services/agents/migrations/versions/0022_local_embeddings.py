"""Embeddings move from OpenAI (1536 dimensions) to a local model (384).

Vectors of different models aren't comparable, so the old ones are emptied, not cast:
the columns are nullable and a null embedding is skipped by the searches. The server's
memory is empty and the dev database can be reset, so nothing is lost that matters.
The downgrade goes back to 1536, also empty.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-02 20:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    ("life_events", "embedding"),
    ("post_memory", "topic_embedding"),
    ("canon_facts", "embedding"),
    ("memory_events", "embedding"),
    ("chapter_summaries", "embedding"),
)


def _resize(size: int) -> None:
    for table, column in COLUMNS:
        index = f"ix_{table}_{column}_hnsw"
        op.drop_index(index, table_name=table, schema="agent")
        op.execute(
            f"ALTER TABLE agent.{table} ALTER COLUMN {column} "
            f"TYPE vector({size}) USING NULL"
        )
        op.create_index(
            index,
            table,
            [column],
            schema="agent",
            postgresql_using="hnsw",
            postgresql_ops={column: "vector_cosine_ops"},
        )


def upgrade() -> None:
    _resize(384)


def downgrade() -> None:
    _resize(1536)
