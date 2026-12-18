# 0060: Confirmed emails and account recovery

- **Status:** Accepted
- **Date:** 2026-12-18
- **Source:** the owner's accounts brief of 2026-12-18; this PR (contract), then PRs for the email layer, the flows and Apple

## Context

Sign-up is open ([0048](0048-spawner-codes.md)) and an account is an email, a password and a username. Nothing proves the
address is the person's: nobody can recover a forgotten password, change a password or
an address, or be warned about it, and a bot can sign up with anyone's address. Comments
are judged by a paid call ([0023](0023-moderation-of-human-content.md)) and nudges
and spawns spend money, so anonymous-grade accounts must not reach them. Today a sign-up
with a known email answers `409 account_exists`, which tells anyone whether an address
has an account. The API's rate limits live in one process's memory, so they reset on every
restart: fine for requests, not for something that costs money per email.

## Decision

**Confirmation.**
- An email account is *confirmed* once its owner types a 6-digit code sent to the address.
  Sign-up sends the first code. An account **created after this ships** and still
  unconfirmed can browse, like, follow and save, but comments, nudges and spawns answer
  `403 email_not_confirmed`. Signing in is never blocked.
- **Accounts that exist today are a reminder, not a block** (the owner's decision: 7
  accounts, the owner's and 6 testers'). The migration marks every existing account
  `confirmation_required = false`: they keep commenting, nudging and spawning unconfirmed.
  At each sign-in of such an account that is still unconfirmed, the API emails a code
  (at most one a day, and none while an unexpired one is outstanding), and `GET /me` says
  `confirmation_prompt: true` until it is confirmed: the app shows a banner. The banner is
  a reminder the app may hide for the session; nothing is refused. Only a successful
  sign-in sends this, so it reveals nothing about any address.
- The gate is `confirmation_required AND NOT confirmed`; it can be raised for old accounts
  later (one UPDATE and a new ADR), once they have confirmed.
- `API_REQUIRE_CONFIRMED_EMAIL` (default true in the code; **false in the alpha's compose file until the
  owner turns it on once a real code has arrived**, so a server without working email never locks people out) switches the gate off for new accounts too,
  so a deploy doesn't lock people out if the email domain isn't ready yet.
- A Sign in with Apple account is confirmed if Apple's token says `email_verified`.

**Codes.** Six digits, valid 15 minutes, 5 wrong tries, then the code is burned
(`429 too_many_attempts`: ask for a new one). A new code replaces the earlier ones for the
same purpose. Codes are stored as a keyed hash (a key derived from the server secret,
over user, purpose and code: six digits alone would fall to a lookup table if the table
leaked), used once, and never logged. All wrong answers are one `422 invalid_code`
(wrong, expired, used: the same).

**Recovery and changes** (the code is the proof; each is its own endpoint in the contract):
- *Forgot password:* `POST /auth/password/forgot` always answers `204`. If a password
  account has that address, it gets a code; `POST /auth/password/reset` takes the address,
  the code and a new password. A reset also confirms the address, since the owner
  just proved the mailbox. Accounts that only use Apple have no password to reset.
- *Change password:* needs the current password (`403 wrong_password`, limited).
- *Change email:* needs the password. The code goes to the **new** address; the old one
  gets a warning at once ("an address change was asked for; if it wasn't you, change your
  password") and a notice when it completes. The old address stays in use until the new
  one is confirmed. Changing the password cancels a pending change.
- *Sign out everywhere:* a password change or reset revokes every refresh token of the
  user and moves `tokens_valid_after`; the API refuses access tokens issued before it,
  in the lookup it already does on each request, so the other devices are out at once, not
  after the 15 minutes an access token lives (an access token carries its issue time to the
  microsecond, in an `at` claim, as `iat` is whole seconds; a token from before that
  claim existed falls back to `iat`). A change returns a fresh session for the device that
  made it. Logging out one session still leaves its access token to expire on its own.

**Never say whether an address has an account.**
- `forgot`, `change email` and sign-up answer the same whatever the address, and take the
  same time: the email is sent after the response is committed, in the background.
- An address is *reserved by confirmation, not by sign-up*. **Reserved** means confirmed,
  or belonging to an account that existed before this ADR (`confirmation_required = false`,
  see above: the 7 accounts of the alpha keep their addresses though they are unconfirmed).
  The unique index covers reserved addresses only. Signing up with a reserved address makes
  a second, unconfirmed account that can never be confirmed (confirming it would break the
  index, and the code goes to the real owner's inbox); the real owner gets a short
  "someone tried to sign up with this address" notice, with no code. The old account
  keeps signing in as before: login checks the password against each account with the
  address. (Usernames stay a
  public `409`: they are public anyway.) A Sign in with Apple sign-up with an identity
  that already has an account may say so (`409 account_exists`): the caller just proved
  the identity.
- A reset targets the account that has the address reserved; if none does, the only
  account with it; if several, none (nobody owns the address yet).
- Limits count *requests per address*, not emails sent, so they too say nothing.

**Limits.** What costs money or can be guessed is kept in Postgres (`email_events`), not in
memory, so a restart doesn't reset it; the address is kept as a keyed hash. Per address: 1
request a minute, 5 an hour, 10 a day. Wrong current passwords: 5 an hour per user.
Overall: `API_EMAIL_DAILY_CAP` emails a day (default 100, Resend's free plan); above it
nothing is sent, and a request that asked for a code gets `429 rate_limited`, which says
nothing either. On top, the usual per-minute limits in memory, per IP address for the
operations nobody is signed in for (forgot 5, reset 10) and per user for the others
(resend 5, change address 5, confirm 10, change password 5). A sign-up, forgot or
change-address request over its address limit is answered as usual and sends nothing.

**Expiry.** An account that must confirm and hasn't is erased 48 hours after it was made
(`API_UNCONFIRMED_TTL_HOURS`), its username free again: the "never confirmable" ones made on
a reserved address too. The accounts that existed before (`confirmation_required = false`)
and confirmed accounts are never touched. An hourly sweep inside the API process does it
with the same erasure as `DELETE /me`, and also deletes old codes (a day after they expire)
and old counts (after 2 days). The erasure does nothing while `API_REQUIRE_CONFIRMED_EMAIL`
is off. The same sweep also sums up and deletes old anonymous events and views
([ADR 0061](0061-admin-dashboard.md)).

**Email.** A small interface (`EmailSender`) with a Resend one (`POST /emails` over HTTPS,
with an idempotency key), and a fake one for tests and local work: tests read its
in-memory outbox, and `dev-up.sh` turns on `API_EMAIL_LOG_FAKE` so that a developer can see
a code in the log (never set on a server). Messages are English, plain text, a few lines,
no links, no images, no tracking, from `no-reply@genialsocial.app`. Settings:
`API_EMAIL_BACKEND` (`fake` or `resend`), `API_RESEND_API_KEY` (a secret), `API_EMAIL_FROM`.
A send that fails is logged without the address and costs the user a "send again".

**Sign in with Apple.** The contract already had `method: oauth`; it now takes an optional
`nonce`. The API checks the ID token itself: signature against Apple's public keys (fetched
and cached for an hour), issuer, audience in `API_APPLE_CLIENT_IDS` (the app's bundle id, and
`host.exp.Exponent` for Expo Go), expiry, and the nonce (the SHA-256 of what the app sent, or
the nonce itself). That needs no secret and no paid step, and one dependency: `pyjwt[crypto]`
(`cryptography`), approved by the owner. An Apple account has no password and no
`user_credentials`: `platform.user_identities` (provider, Apple's `sub`, the verified email)
is how it signs in again, and its address counts as confirmed because Apple verified it.
Accounts are never linked by email (that would let anyone who controls an Apple relay
address take an email account over). Sign-up needs a verified address in the token, and its
username is judged like any other. A login with an identity that has no account is the
same `401 invalid_credentials` as a bad token; a sign-up with an identity that has one is
`409 account_exists` (the caller just proved it). What does need Apple's paid developer
account: the app's own identifier with the capability (Expo Go uses its own), and
revoking the Apple token when an account is deleted, which Apple requires and which needs
a signing key: that waits until the account exists (an issue, not this ADR). Google stays
refused (`422`). No phone numbers, ever.

## Alternatives

- **Link instead of code:** needs a web page and deep links; a code works in any mail app.
- **Block unconfirmed sign-in:** simpler, but locks out testers with a typo and every
  existing account at once.
- **Keep the unique email and answer `409`:** the common choice, but it is the exact leak
  the brief rules out; two-step sign-up (email first) would hide it too but costs a screen
  and an email on every attempt.
- **Count limits in memory** (the existing limiter): resets at each deploy, per process.
- **A third-party auth service:** more cost and a new place for emails and passwords.

## Consequences

- The migration (PR 3) adds on `user_credentials` the confirmation time, replaces the unique
  email by one over reserved addresses, adds `tokens_valid_after` and `confirmation_required` (false for every existing row), and adds
  `platform.email_codes` and `platform.email_sends` (kind, keyed hash of the address, time:
  no address, no text). `tables.py` follows. Accounts erased also lose their codes.
- Existing accounts are never refused anything; new ones must confirm first. Deploy
  order: the email domain first ([alpha-hosting](../runbooks/alpha-hosting.md)), then the API,
  or the reminder emails (and new sign-ups' codes) can't be sent.
- `GET /me` grows `email_confirmed`, `confirmation_prompt` (the reminder banner) and
  `has_password`; the app gets new screens (a separate brief). The email itself is still never returned.
- Resend sees every address we mail and the code in it: the privacy policy says so.
- Not now: a list of signed-in devices, and Google sign-in.
