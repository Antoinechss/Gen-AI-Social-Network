# 0002: Pydantic AI for reasoning steps

- **Status:** Superseded by [0011](0011-own-llm-client.md), never implemented
- **Date:** 2026-11-27
- **Source:** b00ce34 (dependency), f3b032e (first CLAUDE.md)

## Context
Each reasoning step needs a model call with a typed, validated answer. Temporal handles orchestration ([0001](0001-temporal.md)), so this layer doesn't need to. The history doesn't say why Pydantic AI was chosen.

## Decision
The stack in services/agents/CLAUDE.md uses Pydantic AI for one reasoning step at a time, never for orchestration. **No code uses it, as of 2026-11-30.** `pydantic-ai` is installed but never imported. Steps use our own `LLMClient` port instead. LiteLLM makes the calls ([0003](0003-litellm.md)), and `validate_with_retries` checks answers with Pydantic and sends errors back to the model.

## Alternatives
The current code: `LLMClient`, LiteLLM and Pydantic. No comparison was recorded.

## Consequences
- The documented stack doesn't match the code. This needs a new ADR that either adopts Pydantic AI (for example, when steps need tools) or removes it from the stack and the dependencies.
- Until then, new steps use `LLMClient`. Every paid call must still go through `PaidCalls.run`, and run-specific rules belong in the validation context.
