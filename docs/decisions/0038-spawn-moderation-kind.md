# 0038: A spawn form is judged as a `spawn`; the suggestions leftovers go

- **Status:** Accepted (the owner's decision of 2026-12-13)
- **Date:** 2026-12-13
- **Source:** the owner's queue after Session 2's contract 0.14.0; amends [0030](0030-spawn-a-genial.md) and [0034](0034-cartoon-genials.md), applies [0037](0037-suggestions-removed.md)

## Context

ADR 0037 removed suggested genials from the product and left two leftovers in services/agents: the
admin tool's Suggestions page and the moderation server's `suggestion` kind. The spawn pipeline
(ADR 0034) uses that kind to judge its form, with its stricter policy and its verdict that fails
closed. Removing the kind outright would leave the spawn form unjudged.

## Decision

- **The kind is renamed `spawn`**, and nothing else about it changes: the stricter policy
  (`config/moderation_spawn_policy.md`, rewritten for the form's fields: name, age, gender, look,
  personality, voice line, story, city), the `SpawnVerdict` type and its fixed reasons, the same ledger
  step and daily cap, and **failing closed** (only `publish` makes a genial; no answer makes nothing).
  The moderation server answers `422` to the old `suggestion` kind: the API no longer sends it.
  A deploy that updates the API and the moderation server together never leaves a gap.
- **The admin Suggestions page is removed** (`/suggestions`, its store and template, the "suggested
  genials wait" alert on Today). The tables stay (`platform.suggestions`, `suggestion_votes`,
  `suggestion_attempts`): nothing is deleted, and a genial made from a suggestion still names its author.
  Old reports of a suggestion stay in the table, are not listed in the moderation queue (they can't
  be decided any more), and the admin log still shows their old decisions.
- **The form's personality is one free text** of up to 400 characters (`personality`, in step with
  the contract 0.14.0), replacing the three traits. The persona file's `personality_traits` is now
  written by the model from that text (two to four adjectives), never from a list the person gave. The
  text is kept in the run's form; when a spawned genial is imported, `agent.personas.data["spawn"]`
  gets `personality` and `story_start` (the API reads them for `GET /me/genials`).

## Consequences

- An API that still sends the `suggestion` kind (an older release) gets a `422` from the moderation
  server's validation (its client then fails open or closed as before): deploy the API and the agents together.
- The old spawn runs in `.spawn/` made with three traits no longer load in the CLI (their report pages stay).
