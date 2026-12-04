# Put the app on testers' phones (alpha)

The app is published as an **EAS Update** on Expo's free plan, and testers open it in
**Expo Go**, pointed at the alpha server. It stays available when your Mac is off. Testers get
[docs/alpha-testers.md](../alpha-testers.md).

## What Expo requires
- Expo Go only opens projects that the signed-in person owns, or that belong to an
  organization they are a member of ([Expo, May 2026](https://expo.dev/changelog/expo-go-loading-changes-may-2026)).
  So **each tester needs a free Expo account and a seat in your organization**, as a Viewer.
- The free plan ([pricing](https://expo.dev/pricing), read on 2026-12-03): 1,000 monthly
  active users, 100 GiB of bandwidth, 20 GiB of storage, unlimited updates and members. It
  has no overage billing. **Don't switch to a paid plan.**
- The app is on SDK 58: the update's runtime version is `exposdk:58.0.0` (the `sdkVersion`
  policy in `apps/mobile/app.json`), which is what Expo Go for SDK 58 runs.

## The Expo project
`@genial-social/genial`, under the organization `genial-social` (display name "genial"). Its ID
and update address are in `apps/mobile/app.json` (`extra.eas.projectId`, `updates.url`). It was
made with `npx eas-cli@27.11.0 init`.

To publish from a machine, sign in once: `cd apps/mobile && npx --yes eas-cli@27.11.0 login`.

You don't set any environment variable on expo.dev: the publish script bundles on your
Mac with the alpha's settings and uploads that bundle.

## Publish

From the repository's root, on an up-to-date `main`, with `npm install` done in `apps/mobile`:

```sh
scripts/app-publish.sh "what changed"
```

It bundles the app for the alpha server, checks that the bundle really points there,
publishes it on the `alpha` channel and prints the QR code's address. Testers get a newer
version by reopening the project. Each run leaves a folder in `apps/mobile/dist/`: delete old
ones when you like.

## Invite a tester
1. They create a free account on expo.dev and tell you its email address.
2. Organization settings > **Members** > invite that address with the **Viewer** role.
3. They accept, sign in inside Expo Go, and open the QR code.

## Invite codes (sign-up)
While `API_SIGNUP_MODE=invite` on the server, creating an account needs a code
([plan](../plans/invite-codes.md)). Watching needs none.

1. **First** publish an app build with the "Invite code" field (older builds can't send one).
2. Admin tool, **Invites**: one line per tester, each makes one code. Codes are shown once.
   Send each tester theirs. A code works for one account, for 30 days; revoke it there.
3. On the server, set `API_SIGNUP_MODE=invite` in `/opt/genial/.env` and deploy the current
   release again. To open sign-up again, set `open` and deploy.

## What has been tried
- **iPhone, 2026-12-03:** Expo Go signed in to a second account (a Viewer in `genial-social`),
  the QR code of the first publish: the first-launch notice and the terms, then the feed (empty,
  as nothing was published).
- **Android: not tried** (#177). Open the QR code on one before inviting Android testers. Expo Go
  from the store must be on SDK 58.

If it doesn't work on a platform, the other way is test builds (TestFlight, which needs the paid
Apple Developer Program, and an Android APK).

## A quick test from your own Mac
`scripts/app-alpha.sh` serves the app straight from your Mac to a phone on the same Wi-Fi:
open `exp://<the Mac's Wi-Fi address>:8081` in Expo Go. It only works while it runs: use it
for your own checks, not for testers.

If the phone can't reach the Mac (another network, or a Wi-Fi that blocks devices from each
other), use `scripts/app-alpha.sh --tunnel`, which goes through ngrok:

1. Once: `npm install -g @expo/ngrok@4.1.3`.
2. Run it. In a terminal, Expo shows the address and a QR code. It ends in `.exp.direct`;
   `exps://<that name>` opens it in Expo Go. If nothing shows it, ngrok does, on this Mac:
   `curl -s http://127.0.0.1:4040/api/tunnels`.
3. **Stop it (Ctrl-C) when you're done.** While it runs, anyone with the address can load
   the app, and it talks to the alpha server.
