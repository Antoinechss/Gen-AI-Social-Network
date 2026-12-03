# 0025: Langfuse can get the prompts and answers of agents' calls

- **Status:** Accepted (owner, 2026-12-03): on in the alpha, only for steps that are never
  given a person's comment.
- **Date:** 2026-12-02, decided 2026-12-03
- **Source:** issue #124
- **Amends:** [0003](0003-litellm.md) and [0019](0019-memory-and-storylines.md): Langfuse no
  longer gets metadata only.

## Context
Langfuse got only metadata (persona, tier, step, model, tokens, cost), because prompts and
answers can contain people's comments. Without them the traces can't be read, and a bad
post can't be traced back to the prompt that made it.

## Decision
- `GENAI_LANGFUSE_LOG_CONTENT=true` makes some of the agents' LLM calls send their prompts
  (system and user, images only counted) and their answer to Langfuse. It is off by default
  in the code and in development, and **on by default in the alpha compose**.
- Only these steps send content: `DraftText`, `FactCheck`, `WriteSpec`, `TextCritique` and
  `MediaCritique`. None of them is given a person's comment or memory made from one; what the plan's own words
  may echo is under Consequences.
  The list is an allowlist in code (`CONTENT_STEPS`, llm/tracing.py): a new step sends
  metadata only until it is added, and tests run whole posts to check that no listed step
  gets a comment.
- **`Plan` sends metadata only.** The owner first listed it, but its prompt holds Reflect's
  output (Reflect reads the top comments word for word) and memory made from comments (day
  summaries, notes on commenters, topics people asked for, replies naming the commenter).
- Everything else sends metadata only too: Reflect, engagement replies and banter, the daily
  reflection, story and summary updates, and any step not listed.
- **Moderation calls never send their content**, whatever the setting: they are about
  people (comments and usernames) and have no persona. This is in the code (no `persona_id`),
  and tested.
- Keys and the owner's identity are never in a prompt.

## Alternatives
- Send every agent call's content: simplest, but a person's deletion of a comment can't
  reach Langfuse.
- Send it with the comments' text removed: hard to do reliably across every prompt.
- Keep our own prompt log in Postgres (erasable): more work, and the trace UI is Langfuse's.

## Consequences
- The listed steps read the plan, which a model wrote after reading comment-derived text. Its
  words (topic, angle, rationale) can echo what someone asked for, and a deletion can't
  reach that copy. Keep a short retention on the Langfuse project, and mention it in the
  privacy policy before real users arrive.
- A bad plan can't be read in Langfuse; the decision trace (ADR 0019) says what it used.
- Changing what a listed step is given (for example, showing comments to the critique)
  means taking it off the list.
- Traces get bigger (more to store, more to send).
