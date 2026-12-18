# Sign in with Apple

The API checks Apple's ID tokens itself ([ADR 0060](../decisions/0060-confirmed-emails-and-account-recovery.md)):
no secret and no paid step on the server. What you do is on Apple's side and in the app's
build. Apple requires Sign in with Apple in an app that offers another third-party sign-in,
and an in-app way to delete the account (the app has one).

## What the server needs

One setting in `/opt/genial/.env`, then deploy the current commit again
([alpha-hosting.md](alpha-hosting.md)):

```text
API_APPLE_CLIENT_IDS=<the app's bundle id>,host.exp.Exponent
```

`host.exp.Exponent` is what Apple puts in the token when the app runs in Expo Go (the testers'
way in during the alpha): with it, Sign in with Apple works in Expo Go with no Apple account of
ours. Leave the setting empty to keep it off: `method: oauth` is then a `422`.

## What Apple needs (paid: the Apple Developer Program, about USD 99 a year)

Only for a build of our own app (TestFlight, the App Store). Expo Go needs none of it.

1. Enrol in the Apple Developer Program (developer.apple.com/programs), as the person or
   company that will own the app.
2. **Certificates, Identifiers & Profiles > Identifiers**: make the App ID with the bundle
   id in `apps/mobile/app.json` and turn on the **Sign In with Apple** capability. (EAS
   does this itself when the app has `usesAppleSignIn` and you sign in to your Apple account
   during `eas build`.)
3. Set `usesAppleSignIn: true` in the app's iOS config (the app's session does this), and put
   the same bundle id in `API_APPLE_CLIENT_IDS`.
4. **Later, before the public launch:** a Sign in with Apple **key** (Keys > `+`, the
   capability on, download the `.p8` once) so that the server can revoke the Apple token when
   someone deletes their account, as Apple requires. Keep it out of the repository; the
   server doesn't use it yet. Tracked as an issue.

## Check

From a phone with the app: sign up with Apple (it asks for a username), sign out, sign in
with Apple again, and `GET /me` says `email_confirmed: true` and `has_password: false`.
Deleting the account removes the Apple link: signing in with Apple again asks for a username
and makes a new account.
