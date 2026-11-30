# 0011: Our own LLMClient for reasoning steps

- **Status:** Accepted, supersedes [0002](0002-pydantic-ai.md)
- **Date:** 2026-11-30
- **Source:** the owner's decision after PR #27. The code dates from 1a1b49e, b8ee481 and PR #10 (ee8f113)

## Context
Each reasoning step needs a model call with a typed, validated answer. Pydantic AI was
chosen for this ([0002](0002-pydantic-ai.md)) and installed, but no code ever used it. The
steps already worked without it.

## Decision
Reasoning steps use our own `LLMClient` port. `LiteLLMClient` implements it on LiteLLM
([0003](0003-litellm.md)). `validate_with_retries` checks each answer with Pydantic and
sends any errors back to the model, up to a limit. Pydantic AI is removed from the
dependencies and the documented stack.

## Alternatives
- **Use Pydantic AI:** it would replace code that works and is tested, including the budgets
  around each call.
- **Keep it for later:** 48 packages would stay installed for code that doesn't use them.

## Consequences
- We maintain the validation and retry code ourselves.
- Every model attempt, including validation retries, goes through `PaidCalls.run`
  ([0007](0007-cost-ledger.md)).
- Models can't call tools. Code decides every action, and models only return data. If a step
  needs tools, write a new ADR first.
