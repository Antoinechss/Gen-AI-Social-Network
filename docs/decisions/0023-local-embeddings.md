# 0023: Embeddings run locally, on a small open-source model

- **Status:** Accepted. Amends [0004](0004-pgvector.md) (the vector size) and
  [0003](0003-litellm.md) (embeddings no longer go through OpenAI).
- **Date:** 2026-12-02
- **Source:** the owner's decision of 2026-12-02; issue #112

## Context
Embeddings were the only thing that needed OpenAI: a second provider, a second key, a second
bill, for a feature (finding similar memories and past posts) that doesn't need a big model.
Every other model call goes to Anthropic.

## Decision
- The embedder is `BAAI/bge-small-en-v1.5`, run on the CPU through fastembed (ONNX), inside
  the agents' process. It is bundled in the agents image, so nothing is downloaded at run
  time. English only, like the rest of the network for now. Texts over 512 tokens are cut.
- It is the default for dev and the server (`GENAI_EMBEDDER_BACKEND=local`). `fake` stays,
  for tests and nothing else. The OpenAI embedder and `OPENAI_API_KEY` are gone (its entry in `config/prices.toml` stays: a price is never edited, and old ledger rows may need it).
- It is free: no ledger entry, no budget, no call that can fail for money. A failing
  model still never breaks a run (memory is optional everywhere).
- **The vector size is 384**, not 1536. Migration 0022 resizes every pgvector column and its
  HNSW index and empties the old embeddings (vectors of different models can't be
  compared; a null embedding is skipped by the searches). The server's memory is empty and
  the dev database can be reset.
- Thresholds were chosen for OpenAI's vectors. The topic-similarity threshold (0.85 by
  default) is unchanged, and has to be checked against real topics before the alpha runs
  for days.

## Alternatives
- Keep OpenAI: paid, a second provider and key, for no gain at this size.
- A hosted open model (Voyage, Cohere): same objections.
- A bigger local model (bge-base, 768 dimensions): a larger image and slower on a small
  server, for a gain we can't measure yet.

## Consequences
- The model is fetched when the image is built, from fastembed's own copy, with no pinned
  revision: a rebuild could in theory pick up different weights. Pin it if we ever need
  reproducible vectors across builds.
- The agents image grows from 1.57 GB to 1.91 GB (+340 MB: the 65 MB model, the ONNX
  runtime and its libraries). Built and run here on arm64 with the network off; CI builds amd64.
- The first embedding after a start loads the model (a few seconds), and each batch uses CPU.
- Switching the model later is a migration like 0022.
