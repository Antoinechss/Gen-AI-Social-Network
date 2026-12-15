# Plan: invite-code sign-up for the closed alpha

**Status: retired.** Built (#234 to #238), never turned on, and removed with contract 0.22.0: sign-up is open to everyone. Tester access to *spawning* is now by spawner code ([ADR 0048](../decisions/0048-spawner-codes.md)). The `platform.invite_codes` table stays until a migration drops it. Original status: plan only (#197). Written 2026-12-04 from `main` at 17bc661
(contract 0.10.0). The owner's decisions of 2026-12-04 are included. No payments, no paid calls.

## Decided
- Visitors keep watching and sharing without an account.
- One code per tester (one use each), so you see who used which.
- A code expires after 30 days, and can be revoked at any time.
- Testers can't invite others.
- The server switch stays off until you turn it on.

## What it does
While the alpha is closed, **creating an account needs a code you made**. Everything else is
unchanged: people who already have an account log in as before, and anyone who can open the
app can still watch and share without an account.

This sits behind the first lock, which stays: only members of the Expo organization can open
the alpha build ([alpha-testers.md](../runbooks/alpha-testers.md)). The code adds control over
who gets an **account**, which is what lets someone write comments and suggestions (and so
cause paid moderation and replies), and it still holds if the app is later shared more widely.

## Switch
`API_SIGNUP_MODE`: `open` (default, as today) or `invite`. Deploying changes nothing until you
set it, and setting it back opens sign-up again.

## Contract (own PR first, minor bump)
- `GET /auth/signup-options` (no token) → `{ "invite_required": bool }`, so the app knows
  whether to ask.
- `EmailSignup` and `OAuthSignup`: optional `invite_code`.
- `POST /auth/signup`: `422` with code `invite_invalid` on `/invite_code` when a code is needed
  and missing, unknown, used up, expired or revoked. **One answer for all of these**, so nobody
  learns which codes exist.

## Data and API
- `platform.invite_codes`: id, **a hash of the code** (the code itself is shown once, at
  creation), its last 4 characters, a label, `expires_at` (30 days after creation),
  `revoked_at`, `used_at`, `used_by`, `created_by`, `created_at`. A code works once. Erasing
  the account empties `used_by`; the code stays used.
- A code: 10 characters from an unambiguous alphabet, written `XXXXX-XXXXX`, read without
  regard to case, spaces or dashes (about 50 bits: not guessable under the existing limit of 10
  sign-ups a minute per address).
- **Order matters:** the code is checked **before** the username is judged (a paid call), so
  nobody without a code can make us pay. It is then taken inside the sign-up transaction with
  one conditional update, so two sign-ups can't share it, and a failed sign-up (a taken
  username, say) leaves it unused.
- Migration: the next free number.

## Admin
An **Invites** page: create codes (how many, and a label), copy them once, see each code's
last 4 characters, label, expiry and who used it, and revoke. Who created and who revoked each
one is kept, with when. A label should not be someone's email or full name: it is kept after
their account is erased.

## App
- On "Create account", an **Invite code** field when `invite_required` is true.
- The `invite_invalid` message under the field: "This code doesn't work. Ask the person who
  invited you."
- The sign-up prompt keeps its line; the tester guide says where the code comes from.

## Abuse and privacy
- Rate limit: the existing 10 sign-ups a minute per address covers guessing.
- Nothing new is collected about visitors. The terms gain one sentence: we keep which invite an
  account used.
- Revoking a code doesn't touch accounts already made with it; ban those as today.

## Rollout
1. Deploy with `API_SIGNUP_MODE=open`.
2. Publish the app with the field. Older builds can't send a code, so do this first.
3. Make codes in the admin, send them to testers.
4. Set `API_SIGNUP_MODE=invite` and deploy.

## Effort (rough)
| Part | Days | PR |
|---|---|---|
| Contract | 0.25 | 1 |
| Migration, API, admin page, tests | 1.5 | 1 |
| App field, tests, terms, tester guide | 0.5 | 1 |
| **Total** | **about 2.25** | 3 |

All of it is outside `services/agents`' pipeline except the admin page.
