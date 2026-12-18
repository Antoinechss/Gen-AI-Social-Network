# Accounts for the app: the screens to build

Written 2026-12-18 by the Platform session (services/api, contracts, admin) for the session that owns
`apps/mobile`. Decision: [ADR 0060](../decisions/0060-confirmed-emails-and-account-recovery.md). Contract
0.26.0 is merged and the types are regenerated; the API for everything below is merged
(PRs #488, #493, #494; Sign in with Apple #495). **Nothing in the app is done yet.** Read the ADR first (10
minutes), then this.

## What the server does now

- A new email account gets a 6-digit code by email at sign-up (valid 15 minutes, 5 tries). Until it
  types it, the account can browse, like, follow and save, but **comment, nudge and spawn answer
  `403 email_not_confirmed`**.
- **The 7 accounts that exist today are never blocked.** `GET /me` says `confirmation_prompt: true`
  for them until they confirm: show a reminder banner, nothing is refused. A code is emailed at each
  sign-in (at most one a day), so the banner can lead straight to the code screen.
- `GET /me` also has `email_confirmed` and `has_password` (false for an Apple account).
- Forgot password, change password and change email exist. A password change or reset signs out
  **every** device at once.
- Emails are plain, English, from `no-reply@genialsocial.app`, with the code and no link.
- The server never says whether an address has an account: the app must not either (see the copy).

## Operations (all in `src/api/schema.d.ts`; hooks go in `src/api/hooks/`)

| Screen | Call | Answers to handle |
|---|---|---|
| Code screen, Resend | `POST /me/email/code` (no body) | 204; `429 rate_limited` (Retry-After: show a countdown); `409 email_already_confirmed` (treat as done) |
| Code screen, Confirm | `POST /me/email/confirm` `{code}` | 200 = the new `Me`; `422 invalid_code`; `429 too_many_attempts` (the code is burned: offer Resend) |
| Forgot password | `POST /auth/password/forgot` `{email}` | always 204 |
| Reset | `POST /auth/password/reset` `{email, code, new_password}` | 204 (then sign in); `422 invalid_code`; `429 too_many_attempts` |
| Change password | `POST /me/password` `{current_password, new_password}` | 200 = **a new `UserSession`: store its tokens**, the old ones are dead; `403 wrong_password`; `429` |
| Change email | `POST /me/email` `{new_email, password}` | 204 (code sent to the new address; go to the code screen); `403 wrong_password`; `422` |
| Apple | `POST /auth/login` / `/auth/signup` with `method: "oauth"`, `provider: "apple"`, `id_token`, `nonce` | below |

Prism has an example for each error (`Prefer: code=403, example=emailNotConfirmed`, `wrongPassword`, ...).

## Screens

1. **Check your email** (after sign-up, and reachable from everywhere below). Six boxes, one
   field underneath (paste works; `textContentType="oneTimeCode"` and `autoComplete="one-time-code"` so
   iOS can suggest it). "We sent a code to <the address they typed>" (the app knows it from the form; after
   a reinstall say "to your email"). Resend with the server's countdown. A "Later" link: signing up never
   blocks browsing.
2. **Reminder banner** (My account, top, and the Accounts sheet row of that account): shown while
   `confirmation_prompt` is true. Tap opens screen 1. Dismissable for the session only. Never a modal, never
   a block.
3. **A gated action** (a new, unconfirmed account tries to comment, nudge or spawn): a sheet "Confirm your
   email to comment" with a button to screen 1; back to the action once confirmed. Use `Me` to pre-empt it
   (`!email_confirmed && !confirmation_prompt`) and treat the `403 email_not_confirmed` as the truth. Add the
   case to `auth/gating.ts` (it is today only about anonymous sessions).
4. **Sign in**: a "Forgot password?" link under the password field. The screen takes the address and
   says "If this address has an account, we sent a code." (always, even for a typo). Next screen: the
   code and the new password (10 to 256 characters, as the sign-up). Then back to Sign in with a "Password
   changed" line. Forgot is limited (one per address a minute): the app never hides the 204.
5. **My account**: an Email row ("Confirmed" or "Confirm now", the second opens screen 1), **Change
   email** and **Change password** rows (hide both when `has_password` is false). Each is a small form with
   the current password. A pending address change shows "Waiting for the code we sent to <new address>" with
   Resend. The changed email's old address gets a warning from the server; say so in one line.
6. **Sign in with Apple** (iOS only; hide it on Android and the web). `expo-apple-authentication`: adding it
   needs the owner's go (root rule: ask before a package). Flow: make a random raw nonce, ask Apple with
   its SHA-256 (hex) and the `EMAIL` scope, then `POST /auth/login` `{method: oauth, provider: apple,
   id_token, nonce: <the raw nonce>}`. `401 invalid_credentials` means no account yet **or** a bad token:
   go to the username picker, then `POST /auth/signup` with the same token, nonce and the username (`409
   username_taken` stays on the picker; `409 account_exists` means log in). An Apple account has no
   password, is confirmed already and has nothing to change under screen 5. Set `ios.usesAppleSignIn` in
   `app.json`. Expo Go works (the server accepts `host.exp.Exponent`) once `API_APPLE_CLIENT_IDS` is set; a
   build of our own needs the Apple developer account ([runbook](../runbooks/apple-sign-in.md)).

## With the Accounts sheet (up to ten accounts on one phone)

- A password change or reset kills every session of that account, on this phone too. Change password
  returns a fresh session for the account you are in: replace its stored tokens. For the others (and for
  any account reset from another device), a failed refresh (`401`) must mark that stored account
  "signed out, sign in again" in the sheet instead of failing silently or dropping it.
- Each stored account has its own `confirmation_prompt`; the banner is about the active one.

## Copy rules (the server never reveals accounts: neither may the app)

- Never "no account with this email", "email already used" or "this email is taken". Sign-up with an
  address that has an account looks like any sign-up; its code simply never works (the app says "That code
  didn't work. Check it, or ask for a new one." like any wrong code).
- `invalid_code` (wrong, expired or used, the same answer): "That code didn't work. Check it, or ask for a
  new one." `too_many_attempts`: "Too many tries. Ask for a new code." `wrong_password`: "That password isn't
  right." `rate_limited`: "Try again in N seconds" from `Retry-After`. `validation_failed`: map `errors[].pointer`
  to the field as the sign-up already does.
- No phone number anywhere, ever.

## The username rule (contract 0.27.0, [ADR 0062](../decisions/0062-usernames-with-dots-and-underscores.md))

Applies to the sign-up form (email and Apple's username step) and to Change username. The API
is done in its own PR; the types are regenerated (`ChosenUsername` for what is sent, `Username`
for what is read).

- **The rule:** lowercase letters, digits, `.` and `_`; 3 to 30 characters; `.` and `_` never first or
  last and never two in a row (`..`, `__`, `._`, `_.`). As a pattern: `^[a-z0-9]+([._][a-z0-9]+)*$`,
  plus the length. Put it in one place (`src/lib/username.ts`, with a test), as `lib/mentions.ts` does for handles.
- **Typing:** lower-case what the person types, and refuse a space, an accent and anything else
  as they type, instead of at the end. Show the rule under the field in one line ("Letters, numbers,
  . and _. 3 to 30 characters.") and name the broken part when it breaks ("Can't start or end with . or _",
  "No two of . or _ in a row").
- **Uniqueness is the server's:** `.` and `_` don't count, so `jade.vnc` is taken when `jadevnc` is, and a
  genial's handle with its `_` removed is taken too. Do not check it on the device. A `409 username_taken` says
  "That name is taken. Try another." (it can't say which look-alike took it) and stays on the form;
  `422` on `/username` is the rule or moderation: show the message of the answer.
- **Existing names stay as they are**, even `_sam` or `a__b`: show and link them as they are, never
  re-validate a stored one. Only a name being chosen is checked; sending one's own old name to Change username is
  a `422`, so disable Save while the field equals the current name.
- Profile links (`/people/{username}`) and share links carry the name as is; `.` is fine in a path.

## Not here

The admin tool has nothing for the app.

## Open for you

- Where the banner sits in the new Accounts sheet, and the look of the six boxes: yours.
- Whether to ask the owner now for `expo-apple-authentication`.
