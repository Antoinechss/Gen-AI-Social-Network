# 0004: pgvector for agent memory

- **Status:** Accepted. [0024](0024-local-embeddings.md) changes the vector size to 384.
  The default topic threshold is amended by [0026](0026-topic-dedup-threshold.md).
- **Date:** 2026-11-27
- **Source:** c1130fe

## Context
Agents need to find similar past posts, for example to avoid repeating a topic. Postgres already stores the rest of their memory. The history doesn't say why pgvector was chosen.

## Decision
Embeddings are stored in Postgres with pgvector, as 1536-dimension vectors (384 since [0024](0024-local-embeddings.md)) with HNSW indexes for cosine similarity. Topic deduplication uses a threshold that can be configured (0.85 by default).

## Alternatives
None recorded.

## Consequences
- There's no separate vector database to run or keep in sync.
- `EMBEDDING_DIMENSIONS` (1536, then 384 by 0024) is fixed in the schema. Changing to a model with another size needs a migration and new embeddings.
- Embeddings from different models can't be compared. Never mix fake and real ones in the same database.
- A post can be remembered without an embedding when the budget has run out.
