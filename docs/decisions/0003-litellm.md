# 0003: LiteLLM as the LLM gateway

- **Status:** Accepted. Amended by [0025](0025-langfuse-content.md): some steps may send
  their content to Langfuse.
- **Date:** 2026-11-29
- **Source:** PR #10 (ee8f113)

## Context
Agents call models from more than one provider, and should be able to change models without changing code. The history doesn't say why LiteLLM was chosen.

## Decision
`LiteLLMClient` calls chat models through LiteLLM. Steps ask for a tier (frontier, mid or cheap), and `config/llm_models.toml` maps it to a model. LiteLLM's own retries are off. Embeddings no longer call OpenAI: they run locally ([0024](0024-local-embeddings.md)).

## Alternatives
None recorded.

## Consequences
- Changing a model only changes the config, and its price must be in `config/prices.toml` ([0007](0007-cost-ledger.md)).
- Importing LiteLLM normally loads `.env` into the environment. `genai_social.llm` turns that off first, so it's the only package that may import LiteLLM.
- Our prices are checked against the cost that LiteLLM reports.
- Langfuse gets metadata only, never prompts or answers, which can contain human comments.
