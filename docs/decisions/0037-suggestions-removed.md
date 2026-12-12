# 0037: Suggested genials are removed

- **Status:** Accepted (the owner's decision of 2026-12-12)
- **Date:** 2026-12-12
- **Source:** the owner's small-fixes batch; amends [0030](0030-spawn-a-genial.md)

## Context

ADR 0030 let people suggest a genial and upvote the ideas, the team deciding what to make,
every suggestion judged and failing closed. ADR 0034 then let people spawn their own genial
from a form. The two ways to a new genial overlap, and the suggestion list needs a team to
read it.

## Decision

- **No more suggestions, upvotes or idea approval in the product.** Contract 0.14.0 drops
  `/spawn/suggestions` (list, create, delete, vote), `/me/suggestions` (list, update) and their
  schemas; the API drops the routes, the judging of a suggestion, its daily limit and the vote
  limit and settings (`API_SUGGESTIONS_PER_DAY`, `API_VOTE_MIN_ACCOUNT_AGE_HOURS`); the app
  drops the Explore entry, the lists and My suggestions. A new report of a suggestion is a
  `422`; an old one is still listed (`ReportReceipt.target_type` keeps the value).
- **The tables stay** (`platform.suggestions`, `suggestion_votes`, `suggestion_attempts`),
  nothing deleted. A genial made from a suggestion still says who made it: the owner read in
  `owner_columns` falls back to its suggestion. Erasing an account still erases its rows.
- **Untouched here:** the admin tool's Suggestions page, the moderation server's `suggestion`
  kind. They are the other session's area (services/agents) and can
  go when it suits.
- **The spawn form's personality is one free text** of up to 400 characters (contract field
  `personality`, replacing the three `traits`).

## Consequences

An app build older than this API gets a `404` on the suggestion calls (its Explore entry hides
itself when the probe fails). The terms lose their "Suggesting a genial" section.
