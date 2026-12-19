# AI consent and the 18+ box: connecting the app to the server

Written 2026-12-19 by the Platform session (services/api, contracts, admin) for the session that
owns `apps/mobile`. Contract 0.31.0 and the API are merged, and the types are regenerated.

**Publish this only after the server's next deploy** ([go-live-v2](../runbooks/go-live-v2.md)).
The server running today refuses a field it doesn't know, so a sign-up that sends
`age_confirmed` to it fails with a `422`.

## 1. The 18+ box

Send `age_confirmed: true` in the body of `POST /auth/signup`, for email and for Apple. The
server keeps the date. `false` is a `422`: the button stays off until the box is ticked, as now.
Nothing reads it back.

## 2. AI consent

| When | Do |
| --- | --- |
| "Agree" on the sheet | `PUT /me/ai-consent` `{ "version": AI_CONSENT_VERSION }`, then run the held action |
| Deciding whether to ask | ask if `me.ai_consent?.version !== AI_CONSENT_VERSION` |
| "Withdraw" (new, on My account) | `DELETE /me/ai-consent`, and drop the phone's copy |

- `me.ai_consent` is `{ version, agreed_at }` or `null`. **Absent** means an older server: keep
  today's phone-only check.
- The same version again keeps the first date, so a retry is safe. More than 10 changes a minute
  is a `429`.
- If the `PUT` fails, don't run the action as agreed: say it couldn't be saved and let them try
  again.
- **Consents kept only on a phone:** don't upload them by themselves. The date would be wrong, and
  it could undo a withdrawal made on another device. With `ai_consent` `null`, show the sheet once
  more.
- The server refuses nothing to an account that hasn't agreed: the sheet is the only guard.

## 3. The legal pages

`https://genialsocial.app/terms` and `/privacy` are served after the deploy, once the DNS record
is in, with placeholder text until the final one arrives. No app change.
