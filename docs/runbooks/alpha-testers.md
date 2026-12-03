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

## Set up once
The project belongs to the organization `genial-social` (display name "genial"), with the
project slug `genial`: both are in `apps/mobile/app.json`.

1. On your Mac, with `npm install` done in `apps/mobile`:
   ```sh
   cd apps/mobile
   npx --yes eas-cli@27.11.0 login
   npx --yes eas-cli@27.11.0 init
   ```
   `init` creates the project under the organization and writes its ID into `app.json`.
2. Add the update address to `app.json`, under `expo`, with that ID:
   `"updates": { "url": "https://u.expo.dev/<project id>" }`. Commit both through a pull request.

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

## Check before inviting anyone
Publishing and opening an update were not tried: publish once, then open it on an iPhone and
an Android phone **signed in to a second account that you invited as a Viewer**. Expo's
documentation doesn't describe the screen a tester uses; write down what works. Expo Go from
the app stores must be on SDK 58 (Expo announced the store builds after the SDK).

If this doesn't work, the other way is test builds (TestFlight, which needs the paid Apple
Developer Program, and an Android APK).

## A quick test from your own Mac
`scripts/app-alpha.sh` serves the app straight from your Mac to a phone on the same Wi-Fi
(`--tunnel`: elsewhere). It only works while it runs: use it for your own checks, not for
testers.
