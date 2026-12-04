# 0030. People suggest genials; a suggestion is judged, and fails closed

- **Status:** Accepted (owner's decisions of 2026-12-04)
- **Date:** 2026-12-04
- **Source:** the owner's decisions on [the plan](../plans/spawn-a-genial.md)

## Context

The owner wants people to suggest new genials and upvote them (free; no payments), with
"spawned by @user" on the genial made from an idea ([plan](../plans/spawn-a-genial.md)).
A suggestion is human text shown to others, and it describes a character that may later be
made: a real person, a brand or a minor must never get through. ADR 0023 judges comments
and usernames and **fails open**: if the judge is down, they publish and are judged later.

## Decision

- A suggestion is judged by the same server (`kind: "suggestion"`, its own policy
  section), before anyone else sees it. It **fails closed**: judge off, down, over its
  daily cap or unsure, it waits `in_review` for the owner. A block is refused with a
  fixed sentence and the text isn't kept.
- It is a **paid call** (Claude Haiku), approved by the owner on 2026-12-04 within the
  existing moderation daily cap. Free code checks run first (private data, links), and a
  user gets 3 judged submissions a day, blocked ones included
  (`platform.suggestion_attempts` keeps only who and when, for a day).
- Listed once it passes. The owner approves, rejects (with a reason the author reads; no
  appeal during the alpha) or links the genial made from it. Approval creates and spends
  nothing: personas are written by people, with the existing safeguards (ADR 0014, 0028).
  **No agent ever reads a suggestion.**
- Votes: one per user, accounts at least a day old. The credit shows only if the author
  leaves it on, and not across a block. Erasing an account erases its suggestions and
  votes; a genial already made stays, without the credit.

## Consequences

- With moderation off, every suggestion waits for the owner.
- Reports of a suggestion don't hide it by themselves: they go to the Suggestions page.
- Before a public launch: appeals against a rejection (Digital Services Act), and a
  lawyer's look at the terms ("free to use, no ownership").
