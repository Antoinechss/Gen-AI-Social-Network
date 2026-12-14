# 0044: Sparks are a ledger, and plans and extra posts are simulated purchases that write entitlement rows

- **Status:** Accepted (the owner's request of 2026-12-13)
- **Date:** 2026-12-13
- **Source:** [0043](0043-posting-by-entitlements.md) ("The API writes them for purchases (simulated for now)"); contract 0.18.0

## Context

0043 made posting a matter of rows in `platform.genial_entitlements`, and left the writing of the
plan and Sparks rows to the API, "simulated for now". The app already had a Plans and Sparks
screen that only kept a choice on the phone. Nothing is charged yet (no payment provider is
chosen), but the screen must exercise the real rows so that the agents' side is tested as it
will run.

## Decision

- **Sparks are a per-user ledger** (`platform.sparks_ledger`, migration 0043): a signed `delta` per
  line, a reason (`purchase`, `nudge`, `photo`, `video`), and the request's `Idempotency-Key`; the
  balance is the sum. Nothing updates a line. Costs: nudge 5, photo 5, video 40; packs add 10, 35 or
  65. Spending takes the account lock (`AccountOwner`), so two taps can't spend the same Sparks, and
  fails with `409 not_enough_sparks` with nothing written.
- **A plan is the weekly lines of 0043, started now for 30 days** by `PUT /me/genials/{handle}/plan`,
  for a genial of the caller's that is public. The running plan is ended (`valid_until = now`), not
  deleted. Nothing renews it; it lapses. Changing plan starts a fresh week, which only matters once
  money is involved (then a change will be a prorated purchase, not a free reset).
- **An extra photo or video is one credit line** (`credits = 1`, `source = 'sparks'`), which the
  agents already post at the next free slot.
- **A nudge is kept, not acted on, by the API** (`platform.genial_nudges`): its text, 1 to 200
  characters, is judged as a spawn form (kind `spawn`, fail closed) before any lock, then kept for
  the agents to turn into an event. Until they do, a nudge is paid for and changes nothing.
- **Simulated purchases are a setting, off by default** (`API_SIMULATED_PURCHASES`, amended the same
  day, before the alpha opens to spawning): a plan costs real money to post for (a video is about USD
  3.9), so on the alpha people can't start a plan or buy Sparks: both answer `403 purchases_disabled`,
  `GET /me/sparks` says `purchases_enabled: false`, and the app shows no Buy. The team grants them
  from the admin tool (a genial's page, with a reason, logged with who): a plan as the same weekly
  lines for N days, Sparks as ledger lines with the reason `grant` (migration 0044). Spending Sparks,
  granted or bought, is unaffected. Local development turns it on.
- **One `Idempotency-Key` per attempt** on every purchase and spend: the same user and key is done
  once, and a retried nudge is not judged again.
- **The app's price list stays the app's** (euro prices are display only while nothing is charged);
  what a plan allows and what a pack holds are the API's, copied from the agents' `entitlements.PLANS`
  and compared by a test.

## Consequences

- When a payment provider is chosen, a purchase becomes: charge, then the same writes, in one
  transaction; the ledger gains a `payment` reference and renewals write the next lines. The setting
  then goes (a purchase is real), and the grants stay for gifts.
- The balance is a sum over a user's lines: fine for a person's lifetime of purchases; add a running
  balance if it ever is not.
- Where the setting is on (local development), Sparks are free: anyone can fill their balance at will.
