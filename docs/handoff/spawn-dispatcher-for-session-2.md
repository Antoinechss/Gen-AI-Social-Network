# The spawn dispatcher and the kill switch: what the API needs to know

Written 2026-12-13 by the session that builds the spawn pipeline (services/agents), for the
session that owns the API, the contract and the app. This is PR 4 of
[docs/plans/spawn-wiring.md](../plans/spawn-wiring.md). Nothing here changes the contract.

## The kill switch: `platform.switches` (migration 0040)

| Column | |
| --- | --- |
| `name` (PK, text) | `spawns` is the one that exists |
| `enabled` (bool) | **`spawns` is seeded `false`**: nothing is made until the owner turns it on |
| `reason`, `changed_by`, `changed_at` | who, why and when it last changed (the Spawns page of the admin tool writes them; so does `python -m genai_social.spawn.switch`) |

What the API does with it (yours, PR 6 or a follow-up):

- **Read `enabled` where `name = 'spawns'` before it makes any row** in `POST /spawn/genials`, and
  answer `503 spawns_paused` when it is off **or the row is missing** (a missing row is off). Read it
  before the judge too, so that a paused system never pays for a verdict.
- It is a plain table: the mapping is already in `platform_api/tables.py` (`SwitchRow`). The API never
  writes it: only the owner, from the admin tool or the command.
- Spawns that are already `creating` or `spawning` when it goes off are not failed: their `step`
  becomes `paused` ("we'll finish soon") and they go on when it is back on (`step` is `queued` again).
  Time the switch was off does not count towards a spawn's timeouts.

## Confirmed: the voice approval provider is `fal`

`spawn_approvals.provider` must be `"fal"` (your `VOICE_PROVIDER`): the worker's media client asks for
exactly that value and the sample's sha256, and finds your row. The workers only **read** and **claim**
it (set `call_id`); they never write one.

## What the workers do to a spawn (so that the API never fights them)

- **The queue.** You queue a phase with one statement (`queued_phase`, `phase_seq + 1`, `claimed_at =
  NULL`, `step = 'queued'`), as `_queue` already does. The dispatcher claims it, runs it, and ends it
  with one statement guarded by that `phase_seq`: if you queued something else meanwhile, the old
  phase ends without touching the row.
- **`looks`** (status `creating`): the persona file, three checked looks and three voice samples, then
  `looks_ready` with `expires_at = now + 72 h`, `step = NULL` and `tries_used + 1`. A "try again"
  (`POST .../looks`) makes only new looks and keeps the voices; it counts when the set is ready, so do
  **not** raise `tries_used` yourself.
- **`finish`** (status `spawning`, after your pick): keeps room in the spawn pool, draws the other
  angles, imports the genial, then `spawned` with `persona_id`. While the pool has no room the spawn
  stays `spawning` with `step = 'queued'`; after 30 minutes it fails as `busy` and is refunded.
- **Failures** set `status = 'failed'`, a `failure_reason` of the contract's, `ticket = 'refunded'` and a
  `spawn_ticket_events` row. A spawn nobody picks for 72 h becomes `expired` (`ticket = 'released'`).
  One stuck in `creating` for 15 minutes or in `spawning` for 30 (with nothing queued, or a phase that
  never ends) fails as `timed_out`. You can rely on `409 active_spawn` never lasting longer than that.
- **Rows it writes for you to read:** `spawn_looks` (a look is served only when `passed_check` and
  `current` and `deleted_at IS NULL`), `spawn_voices` (`media_uri` is a `media://<uuid>.mp3`;
  `clip_sha256` is what your approval binds to). The files are in the private bucket.
- **Never read `spawns.state`:** it is the pipeline's own JSON (and holds the form's text).
- **Erased accounts.** Deleting a user cascades to their spawn rows; the workers re-check the spawn before
  every phase (a deleted spawn is `stale`: nothing is made), and **an hourly sweep deletes the files** such
  a spawn made, from storage and from the worker's folder. You do not need to do anything for the files.
  `erase_account` only has to delete the rows (the cascade does).
- **Cleanup by age** (also hourly): candidate looks and voices that were not picked are deleted 7 days after
  the spawn ended (`deleted_at` is set: never serve a row with it set), and the form's text and the
  pipeline's state of a spawn that made no genial are blanked after 30 days (`form` becomes `NULL`,
  `form_blanked_at` is set).

## For the other tables

`spawns.hold_waiting_since` (added in 0040) is the workers' only: when a `finish` began waiting for room.
`spawns.extra_cap_usd` is how much the cost cap of one spawn is raised by (a remake's allowance): the
workers read it; nobody writes it before PR 5.

## Still to come (mine)

PR 5: the import (the persona row, files, voice, place and avatar), `agent.personas.published_at` and
`live_persona()` hiding a genial until the owner approves its intro, so that `MyGenial.visibility` and
`intro` can be answered from the row; the intro phase and its remake; ADR 0039.

## PR 5 (the import and the intro): what changed for the API (written 2026-12-13)

I changed two things in `services/api`, both small; please look at them in the review (the kill switch is already read from `platform.switches` there, from your #335):

- **`agent.personas.published_at`** (migration 0041; mapped in `tables.py`). A house genial has it (the
  migration set it for every existing row, and it defaults to `now()`). **A spawned genial is imported with
  it NULL and the owner's approval of its intro sets it.** `live_persona()`, `live_post()` and
  `author_is_live()` all hide a genial with it NULL, like an archived one. A new query on personas or posts
  must use them as before; `owned_persona()` (not archived, published or not) is only for the owner's own
  views: `list_mine` uses it, and so should anything that shows the owner their own spawned genial.
  `GET /spawn/genials/{id}` already reads the persona without `live_persona()`.
- **`MyGenial.visibility`** is `hidden` while `published_at` is NULL; **`MyGenial.intro`** is the spawn row's
  `intro_status` (`making` while the intro is made, `in_review` while the owner has it in the admin queue,
  `remake` after a first rejection, `approved`, `rejected` after a second one, `pending` if it failed) and
  `intro_remakes_left`. A genial with no spawn row reads `approved` if published, else `pending`.

What the worker does after the pick, for what you show: `spawning` (angles, import) then `spawned`; the genial
exists but is hidden, its intro is made (`intro_status = making`, a few minutes, after `spawned`), and goes to the
owner's review queue (`in_review`). A rejected intro is made again once (`remake`).
`spawns.queued_phase = 'intro'` is how the dispatcher knows; the API never queues it.
