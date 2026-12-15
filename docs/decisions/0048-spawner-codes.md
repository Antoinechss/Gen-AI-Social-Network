# 0048: Spawning is for testers with a spawner code; sign-up is open

- **Status:** Accepted (the owner's decision of 2026-12-15); replaces the plan in [invite-codes.md](../plans/invite-codes.md)
- **Date:** 2026-12-15

## Context

The alpha has two kinds of people. Everyone who signs up can watch, like and comment. A
spawn is a paid run for the owner (images, voices, music, video), so only a few testers may
start one, each for one genial. The old plan gated *sign-up* with invite codes
(`API_SIGNUP_MODE`); it never went live and gates the wrong thing: an account costs nothing,
a spawn costs money.

## Decision

- **Sign-up is open to everyone, with no code.** The invite-code check, `GET
  /auth/signup-options`, the `invite_code` field, the app's field and the admin's sign-up
  invites page are removed (contract 0.22.0). The table `platform.invite_codes` stays, unused,
  until a migration drops it.
- **Spawning needs a spawner code.** One code is one person and works once
  (`POST /me/spawner-code`). A user without one gets `403 spawner_code_required` from `POST
  /spawn/genials`, before the form is judged (no paid call). Codes are `GNL-XXXX-XXXX`, made
  and revoked (while unused) in the admin tool, and stored in plain text: the owner sends them
  by hand and needs to look them up. They are worth one genial each, not an account.
- **One genial each.** A spawner has an allowance of 1 plus any bonus the owner grants (with a
  reason). `spawns_left` is derived, never counted: the allowance minus the user's spawns whose
  ticket is `held` or `consumed`. A spawn that fails, expires or is refunded has a `released`
  or `refunded` ticket, so it gives the genial back by itself; one that becomes a genial keeps
  it. At 0, `403 spawn_limit_reached`.
- **Guessing is limited** to 5 wrong codes an hour per user, kept in the database
  (`spawner_code_attempts`), so it holds across restarts and processes.
- **The owner can make a user a spawner** without a code, and grant more spawns, in the admin
  tool (the owner's own account, @elias_builds' owner). Every grant is logged.

## Alternatives

- Keep the sign-up codes and add spawn limits to them: gates the wrong thing, and a tester who
  only wants to watch would still need a code.
- Hash the spawner codes like the old invites: they are worth one genial and are sent by hand
  to 15 people, so being able to look them up outweighs a database leak of unused codes.
- A counter for the allowance: it drifts when a spawn is refunded by another service. The
  tickets already say what happened.

## Consequences

- Revoking works on unused codes only; stopping someone who already redeemed one is a
  sanction (ADR 0023), not a code revocation.
- The pipeline (services/agents) changes nothing: it keeps writing `spawns.ticket`.
