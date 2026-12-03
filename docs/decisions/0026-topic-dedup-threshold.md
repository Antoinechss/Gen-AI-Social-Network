# 0026: The topic-dedup threshold is 0.82 with the local embedder

- **Status:** Accepted (owner, 2026-12-03)
- **Date:** 2026-12-03
- **Source:** issue #149
- **Amends:** [0004](0004-pgvector.md) and [0024](0024-local-embeddings.md): the default
  threshold.

## Context
The default of 0.85 was chosen for OpenAI's vectors. Embeddings now run locally on
bge-small ([0024](0024-local-embeddings.md)), whose similarities are spread differently.

## Decision
- `DEFAULT_TOPIC_SIMILARITY_THRESHOLD` is 0.82.
- The rule (owner): wrongly block as few distinct ideas as possible while catching
  rewordings. On 35 distinct and 35 reworded pairs, 0.82 is the lowest value in steps of
  0.01 that blocks no distinct pair; it catches 17 rewordings, against 13 at 0.85
  ([results](../../services/agents/tests/topic_threshold/results.md)).

## Alternatives
- 0.80: catches 23 of 35 rewordings and blocks 1 of 35 distinct pairs.
- Keep 0.85: blocks no distinct pair either, and catches fewer rewordings.

## Consequences
- About half of the rewordings still pass: dedup only catches close repeats, and the human
  review of every post catches the rest.
- The evidence is mostly written pairs and embodied personas' ideas, while the check only
  runs for faceless ones. Measure again on their real topics (issue #156).
