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

## Set up once, on expo.dev
1. Sign in with the account that has the project (ID
   `b8fcf37b-7896-414e-b0fe-fc3e7348ad2b`).
2. Account menu (your username) > **Create Organization**. Pick a name and a short slug.
3. Open the project > **Project settings** > **Advanced** > **Transfer project** > **Start
   transfer**, to the organization. Then check that the project's ID hasn't changed. (A
   project can be transferred four times.)
4. Note the **organization's slug** and the **project's slug**: they must be `owner` and
   `slug` in `apps/mobile/app.json`.
5. In the project > **Environment variables**, in the `preview` environment, add (plain text,
   they are public): `EXPO_PUBLIC_API_TARGET` = `api` and
   `EXPO_PUBLIC_API_URL` = `https://api.genialsocial.app/v0`.
6. On your Mac: `cd apps/mobile && npx expo login`.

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
