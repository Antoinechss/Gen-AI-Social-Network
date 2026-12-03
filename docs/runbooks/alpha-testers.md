# Put the app on testers' phones (alpha)

The app runs in **Expo Go**, pointed at the alpha server. Testers get
[docs/alpha-testers.md](../alpha-testers.md) and a link or QR code.

## Serve it

From the repository's root, on your Mac, with `npm install` done in `apps/mobile`:

```sh
export EXPO_PUBLIC_CONTACT_EMAIL=<the address testers should see>   # the Contact screen
scripts/app-alpha.sh            # testers on your Wi-Fi
scripts/app-alpha.sh --tunnel   # testers elsewhere
```

It checks that `https://api.genialsocial.app/v0` answers, then starts Expo. Send testers the
QR code or link it prints. **It only works while that window runs and the Mac is awake**, and
the app uses the real alpha server: real accounts and real data.

## Check these before inviting anyone

None of this was verified on a phone:

- **Expo Go's version.** The app is on SDK 58. Expo announced SDK 58 before its store builds
  were out; open the app on your own iPhone and Android phone with the store's Expo Go first.
- **Signing in to Expo.** Since September 2026, Expo Go asks people who open a development
  server to be signed in, to the same Expo account as the machine serving it. If a tester's
  phone asks for that, **don't share your account**: choose another way below.
- **The tunnel** needs `npx expo login`. Expo may offer to install its tunnel package the
  first time.

## If a live server isn't enough

For 8 to 15 testers over two weeks, a server on your Mac is fragile. Each other way needs a
decision (an account, a dependency or money):

| Way | Needs | Not verified |
|---|---|---|
| EAS Update, opened in Expo Go | an Expo (EAS) account, probably the `expo-updates` package | whether testers outside the project can open it, especially on iPhone |
| Test builds: TestFlight (iPhone), an APK (Android) | EAS Build, and the Apple Developer Program (paid, yearly) for TestFlight | review times and cost |

Test builds don't depend on Expo Go or on your Mac, and testers need no Expo account.
