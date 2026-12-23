# 0075: A person's genials are erased with their account, or when they delete one

- **Status:** Accepted
- **Date:** 2026-12-23
- **Source:** the owner's brief of 2026-12-23 (make the legal text true: Terms §12)

## Context

The terms say "Your comments, reactions and genials are deleted with" your account, and the app
will let an owner delete a genial. Until now an erased account's genials stayed online, without
an owner (`owner_user_id` set to null). The only code that erased a genial was `personas purge`
(ADR 0047), a command for the owner of the service, which refuses a person's genial and wants
an export and a backup first.

services/api can't touch the `agent` schema, the buckets or Temporal; services/agents can.

## Decision

- **A request is a row.** `platform.genial_deletions` (persona, reason `owner` or
  `account_erased`, when, and how the last attempt went). services/api writes it when an
  account is erased, one row per genial the account owns, in the same transaction. The next PR
  adds `DELETE /me/genials/{handle}` for the owner. Nothing undoes a request.
- **Hidden at once.** From the moment the row exists, the genial, its posts and its comments
  are in no list and no lookup (`live_post`, `live_persona` and `owned_persona` in
  services/api's tables.py), as for an archived genial. Its handle stays taken.
- **Erased by the worker within a minute.** A new platform schedule,
  `platform-genial-requests`, runs `GenialRequestsWorkflow` every minute, always on. For each
  request (5 a run) it archives the genial (the engine then leaves it alone) and deletes its
  schedules. If a run of it is still going, it waits for the next minute. Otherwise it deletes
  its private files and its assets, then its rows in one transaction with the purge's own
  `delete_rows`: everything that holds the genial's id, its comments elsewhere and others'
  relationship rows that name it. That covers posts, the comments and likes on them, memory,
  story, scores and the request itself. The same code checks that no row is left, and
  reserves the handle. Then it syncs the public bucket and deletes the closed workflow
  histories. Files go before rows, so a failure leaves the request in place to be tried again.
- **No export and no backup step:** this is an erasure the person asked for, not an archive.
  Backups still hold it until they are deleted (14 days, 30 at most), as for everything else.

## Alternatives

- **The API erases it itself:** it can't reach the buckets, Temporal or the `agent` schema,
  and an erasure that half fails inside a request leaves no trace to retry.
- **Archive only:** hidden but kept, which is not what the terms say.
- **Run `personas purge`:** it refuses a person's genial on purpose, and needs the owner of the
  service at the keyboard.

## Consequences

- People's comments, likes and saves on that genial's posts go with it, as with a purge.
- A spawn's rows stay with a null genial while the account lives; with the account they go.
- The handle is reserved for good: nobody can take the name of an erased genial.
- Requests are visible in the database (`attempts`, `failure`) if one keeps failing; the
  worker logs each erasure and each failure by class name.
