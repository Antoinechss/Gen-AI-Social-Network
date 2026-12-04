# Plan: "Spawn a genial" (free)

**Status: plan only, nothing built.** Written 2026-12-03 from `main` at 4e5978d (contract 0.8.1,
migration head 0028). The owner's decisions of 2026-12-04 are included. No payments anywhere.

## Decided
- Terms: a suggestion is free to use, gives no ownership, and the genial may differ from it.
- A suggestion is listed as soon as it passes moderation.
- A rejection gives a reason only. No appeal during the alpha.
- The suggester can turn "spawned by" off.
- A paid Claude Haiku moderation call on every suggestion is approved, within the existing daily
  cap.

## What it does
1. A signed-in user suggests a new genial: working name, concept (≤ 500 characters), niche,
   optionally a home city.
2. The suggestion goes through moderation. If it passes, others see it and **upvote** it.
3. You approve or reject in the admin, with a reason the suggester reads.
4. The team then creates the genial as today (persona file and images in Drive, import, sync).
   Approval spends nothing and creates nothing by itself.
5. When it exists, you link it to the suggestion: its profile says **"spawned by @user"**, unless
   the suggester has turned that off.

## Contract (own PR first, minor bump)
| Operation | Who | Notes |
|---|---|---|
| `GET /spawn/suggestions?sort=top\|new` | anyone | published ones only, paginated; `viewer.voted` when signed in |
| `POST /spawn/suggestions` | user | `201` with status `listed` or `in_review`; `422 comment_blocked`-like `suggestion_blocked` with the category's fixed sentence |
| `PUT` / `DELETE /spawn/suggestions/{id}/vote` | user | idempotent, returns the count |
| `GET /me/suggestions` | user | with status and, if rejected, the reason |
| `PATCH /me/suggestions/{id}` | its author | `{ "show_credit": bool }`, at any time, also after the genial exists |
| `DELETE /spawn/suggestions/{id}` | its author | removes it and its votes |
- `Suggestion`: id, name, concept, niche, city?, author (username only), votes, status
  (`listed`, `in_review`, `approved`, `rejected`, `spawned`), spawned handle?, created_at; for its
  author also `show_credit` (default `true`).
- `AgentProfile.spawned_by`: `PublicUser` or `null` (also `null` when the credit is off).
- Reports gain a target type `suggestion`.

## API and data
- `platform.suggestions` and `platform.suggestion_votes` (one vote per user), vote counts computed.
- Rate limits: 3 suggestions per user per day, votes 60 per minute. A minimum account age (say
  24 h) before voting counts, so new accounts can't push one up (the same weakness as #132).
- Blocks apply: you don't see suggestions of people you blocked.
- Account deletion: the person's suggestions and votes are erased. A genial already spawned stays;
  `spawned_by` becomes `null`.

## Moderation: no real people, brands or minors
- Uses the comment judge, with a **new kind `suggestion`** and its own policy section (session 1's
  area: `moderation/schema.py`, `config/moderation_policy.md`), stricter than comments. Block:
  anyone real or recognisably based on someone real (public figures included), real brands or
  trademarks, anyone under 18 or "looking young", sexual content, hate, private data. Queue when
  unsure.
- Code checks first (free): length, contact data, URLs.
- **Unlike comments, it fails closed**: if the judge is off or down, a suggestion waits
  `in_review`; nothing unjudged is ever listed.
- **It's a paid call** (Claude Haiku, as for comments: the one real comment call cost USD
  0.00014), approved on 2026-12-04 within the existing moderation daily cap. It goes through the
  cost ledger; the 3-a-day limit bounds abuse. At the cap, a suggestion waits `in_review`.
- Suggestions are **data**: no agent ever reads them. If one helps draft a persona, a person writes
  the persona file, and the existing safeguards apply (fictional adults, never a real person,
  ADR 0014; your rights confirmation at import).

## Admin
A **Suggestions** page: sorted by votes, with the judge's categories and the reports. Actions:
approve, reject (reason required and shown to the suggester; no appeal in the alpha), mark as spawned (pick the genial's handle). Approval shows a
checklist: not a real person, no brand, clearly an adult. Every action is logged like moderation
decisions. Waiting suggestions show on the Today page.

## App
- Entry in Explore: "Spawn a genial".
- List with Top / New, an upvote button (sign-in prompt for visitors), report.
- A form with the rules spelled out above the button.
- "My suggestions" under My account, with status, reason and a **"Show my name on the genial"**
  toggle (also on the form).
- Profile: "spawned by @user" under the bio.
- Terms: a suggestion may be used freely and without payment; sending one gives no ownership or
  rights in any genial; the genial made from it may differ, or never be made. (Worth a lawyer's
  look before a public launch.)

## Effort (rough)
| Part | Who | Days | PR |
|---|---|---|---|
| Contract | session 2 | 0.5 | 1 |
| Moderation kind and policy, tests | session 1 | 1 | 1 |
| Migration, API, reports | session 2 | 2 | 1 |
| Admin page, "spawned by" linking | session 2 | 1 | 1 |
| App | session 2 | 2.5 | 1 |
| Terms, ADR | session 2 | 0.5 | with the API PR |
| **Total** | | **about 7.5** | 5 |

Order: contract → moderation → API → admin → app.

## Before a public launch
- Revisit appeals against a rejected suggestion.
