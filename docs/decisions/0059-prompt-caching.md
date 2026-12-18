# 0059. Prompt caching of the genial's fixed prompt

Status: accepted (2026-12-18). Amends 0011.

## Context

The owner asked for Anthropic's prompt caching on the long fixed parts of the engine's
prompts, everywhere, with the saving shown. Every call the LLM client makes for a genial
starts with the same system prompt: its identity, about 1,900 characters. What follows it
(memory, the story, comments, the step's instructions and data) changes with every call.

A cache read costs 0.05x the input price on Sonnet 5.5 and 0.1x on Haiku 5.5; a 5-minute
write costs 1.25x. A prefix under 512 tokens is not cached at all, and costs nothing more.

## Decision

1. **The system prompt is marked for the cache** (`cache_control`, 5 minutes) on every call
   of `LiteLLMClient` (`llm/client.py`): the engine, the spawn steps, moderation and the lab.
   Nothing after it is marked: a mark on what varies would pay the write premium for
   nothing. No 1-hour cache: a genial's calls of the same model are minutes apart within a
   run and hours apart between runs, so the doubled write would never pay back.
2. **The cache is priced as it is billed.** `Units` gets `cache_read` and `cache_write`
   (input tokens read from and written to the cache; `tokens_in` is now only what is at the
   full price), and prices.toml gets new versions of the two models, dated 2026-12-18, with
   the cache's prices from Anthropic's price page. Haiku's long-prompt price counts cache
   tokens in a prompt's length, as Anthropic does. LiteLLM's cost and ours agree, so a
   cached call is not flagged as a price mismatch. The Costs page and Langfuse show both.
3. **Worst cases don't change.** They already count one token per byte of the prompt,
   several times what a write premium on the system prompt can add.

## What it saves

Little, and the bench measures it. On a 3-genial, 3-day dry run (353 calls, simulated
time), the system prompt is about 450 tokens at 4.2 characters a token, then nothing is
cached and nothing is saved, or about 540 tokens at 3.5, then 281 of the calls read it and
about 3% of the text cost is saved. Most of the cost is output, and most of a call's input
is what varies.

A larger saving needs each step's long fixed instructions in the cached part, before what
varies. That changes what every prompt looks like to the model, so it is its own change,
measured on the bench first.

## Consequences

- The real saving shows in the ledger (`cache_read`, `cache_write`) and on the bench's
  cost lines; a real run is the only way to know if the system prompt is over the minimum.
- A new model needs its cache prices in prices.toml, or a cached call is priced by LiteLLM
  only (the price book's cross-check refuses a unit with no price).
