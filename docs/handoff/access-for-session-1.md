# Spawner access for the agents session: what it changes for you

Written 2026-12-15 by the Access session, for the session that works in services/agents (spawn
tables and pipeline). The decision is [ADR 0048](../decisions/0048-spawner-codes.md); contract 0.22.0.

## Short version

**Nothing in the pipeline changes.** Keep writing `platform.spawns.ticket` exactly as today
(`held` at the start, `consumed` at the pick, `released` on expiry, `refunded` on failure or a
second intro rejection). The API derives each user's allowance from it.

## What was added (migration 0048, `platform` schema)

| table | what it is |
| --- | --- |
| `spawner_codes` | tester codes `GNL-XXXX-XXXX`, in plain text, one person each: `redeemed_by`, `redeemed_at`, `revoked_at`, `revoked_by`, `label` |
| `spawners` | a row per user who may spawn: `source` (`code` or `admin`), `code_id`, `bonus` (extra genials) |
| `spawner_grants` | the owner's grants and why (a spawner made without a code, or `bonus` spawns) |
| `spawner_code_attempts` | tries at redeeming a code, for the limit of 5 wrong ones an hour. No code text |

Mirrored in `db/api_tables.py` (`SpawnerCodeRow`, `SpawnerRow`, `SpawnerGrantRow`,
`SpawnerCodeAttemptRow`) and in services/api's `tables.py`. The old `invite_codes` table stays
(retired, nothing reads it).

## The rule your spawns now meet

`spawns_left = 1 + spawners.bonus - count(spawns where ticket in ('held', 'consumed'))`, and 0 for
a user with no `spawners` row. `POST /spawn/genials` answers `403 spawner_code_required` or
`403 spawn_limit_reached` **before the judge** (no paid call), after the idempotent replay. A user
with a spawn in progress still gets `409 active_spawn`.

So **a failed, expired or refunded spawn gives the genial back only if its `ticket` says so**
(`refunded` or `released`). If you add a way for a spawn to end, set the ticket in the same update,
as `spawn_queue.py` does today.

## Things to know

- Spawns that exist today count against their owner's allowance once that owner is a spawner.
  The owner's own accounts get extra spawns with a grant in the admin tool (**Spawner codes**).
- Erasing an account deletes its `spawners`, `spawner_grants` and `spawner_code_attempts` rows;
  its code stays redeemed (`redeemed_by` empties).
- The admin tool (services/agents/admin) gets the Spawner codes page in the next PR (it replaces
  the sign-up Invites page, which is gone).
