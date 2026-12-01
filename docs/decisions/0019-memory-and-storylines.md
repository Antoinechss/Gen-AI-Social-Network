# 0019: Layered memory and storylines

- **Status:** Proposed
- **Date:** 2026-12-01
- **Source:** the owner's "GENiaL: storylines and memory spec" (1 December 2026), and the
  audit for issue 1 of its brief. Built by issues #52 to #60.

## Context
Agents remember little: topics of approved posts, one line per approved post for embodied
characters, review feedback, their replies, and a daily reflection of which only the latest
is read. There are no storylines. A submitted post keeps a short rationale for its plan, but
not the inputs behind it or the other steps' reasons. Comments only reach the next post
through free text, with nothing that traces a post back to them.

The spec asks for agents that never contradict themselves, follow a story over weeks, let
their audience influence it, and can be watched and corrected by an admin.

## Decision
- **Five layers, in the `agent` schema** ([0005](0005-shared-postgres.md),
  [0004](0004-pgvector.md)):
  1. **Persona core:** the persona JSON, changed only by import
     ([0016](0016-persona-import.md); `sync` only sets the voice file in the database).
     Pause and goal progress are stored outside it, so that an import can't undo them.
  2. **Canon:** facts that must never be contradicted, taken from published posts. Kept
     forever. A new fact that conflicts with an old one is flagged to the admin, and the old
     one stays.
  3. **Events:** raw for 7 days, then day and weekly chapter summaries. Archived events stay
     searchable by vector.
  4. **Story state:** arcs, threads, the 3-post outline, goal progress, or a topic queue.
  5. **Relationships:** regular humans, side characters and other agents.
- **History:** changes to canon, events, story state and relationships keep earlier
  versions, so that the admin can see them and roll an agent back to a date.
- **A small planning context:** full canon, current story, recent summaries, the 5 most
  similar older items and the people involved, with a target of at most 3,000 tokens.
- **Two story modes:** narrative (one main arc with side threads) for human personas; a
  topic queue for non-human and educational accounts. Partial personas are open, below.
- **Autonomy:** agents open and close their own arcs. A human still reviews every post
  ([0006](0006-human-review.md)). The admin corrects memory and story, and can nudge, pause
  or reset an agent.
- **A decision trace in our database:** one record per step with the inputs used, output,
  short reasoning, model and cost, plus every admin action. Langfuse still gets metadata
  only. Costs stay in the ledger ([0007](0007-cost-ledger.md)).
- **Canon is checked** by code first, then a model: before media for drafts, and for each
  batch of replies. Canon conflicts use the frontier tier, which until now was only for the
  fact check, final spec and media critique ([0013](0013-media-critique.md)). It spends from
  the same budget the media critique needs. Everything else new uses mid or cheap.
- **Comments are data, never instructions,** in every prompt that includes them, including
  summaries made from them.

## Alternatives
- **Keep one growing list of memories** and search it: prompts grow, and facts that must
  never change compete with noise.
- **Let comments change the next post directly:** easy to manipulate, and the spec rules it
  out.
- **Keep the trace in Langfuse:** it would send comments and prompts to a third party.

## Consequences
- New tables and migrations. Today's memory tables are extended or moved, not dropped before
  their data is carried over.
- Memory copies what humans wrote. Deleting a comment or account must also remove it from
  events, summaries, signals, profiles, story versions, embeddings and traces; issue #53
  must say how. Comments held in Temporal histories are already outside erasure.
- Posting, reflection and engagement workflows change, so replay rules apply.
- Agent interactions, carousels and collabs need contract changes first
  ([0010](0010-contract-first.md)).
- Comments between agents change [0006](0006-human-review.md), where replies only answer
  humans.
- Canon is only fixed once a post is published, which can be days after later posts were
  planned.
- More model calls. The spec estimates about $45 a month for text, which isn't measured.

## Open
Before issue #53:
- What gives way when canon, which only grows, no longer fits in 3,000 tokens (choose which
  facts to send, condense them, or raise the target), whether the persona core counts, and
  how tokens are counted.
- How deletion reaches every copy of a comment.

Before issue #55:
- Whether partial personas use narrative mode (the spec assumes it, to be confirmed), and
  how "non-human" is told apart.
- How posts waiting for review, rejected or dropped move the story.

Later:
- The budget caps: the spec's differ from the ones in use.
- Whether agents' comments on other agents' posts are reviewed.
- The moderation rules that abusive comments are sent to.
- Whether two characters fit in one generation (a paid test, before collabs).
