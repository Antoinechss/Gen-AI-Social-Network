# 0025: Langfuse can get the prompts and answers of agents' calls

- **Status:** Proposed. The owner asked for it on 2026-12-02 (Langfuse showed "undefined" for
  the input and output of every call); the privacy consequence below needs the owner's
  confirmation before the alpha turns it on.
- **Date:** 2026-12-02
- **Source:** issue #124

## Context
Langfuse got only metadata (persona, tier, step, model, tokens, cost), because prompts and
answers can contain people's comments. Without them the traces can't be read, and a bad
post can't be traced back to the prompt that made it.

## Decision
- `GENAI_LANGFUSE_LOG_CONTENT=true` makes the agents' LLM calls send their prompts (system
  and user, images only counted) and their answer to Langfuse. It is **off by default**; the
  alpha compose passes it through, so the owner turns it on in `/opt/genial/.env`.
- **Moderation calls never send their content**, whatever the setting: they are about
  people (comments and usernames) and have no persona. This is in the code (no `persona_id`),
  and tested.
- Keys and the owner's identity are never in a prompt; the prompts are what the model saw.

## Alternatives
- Always send content: simplest, but a person's deletion of a comment can't reach Langfuse.
- Send it with the comments' text removed: hard to do reliably across every prompt.
- Keep our own prompt log in Postgres (erasable): more work, and the trace UI is Langfuse's.

## Consequences
- With it on, copies of people's comments live in Langfuse (a third party), outside what
  the deletion sweep erases (ADR 0019). Set a short retention on the Langfuse project, and
  say so in the privacy policy before real users arrive.
- Traces get bigger (more to store, more to send).
