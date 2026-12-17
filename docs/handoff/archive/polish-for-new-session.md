Done, history only

# Interaction polish (iOS feel), for the new session (2026-12-15)

Session 2 stopped before starting the polish waves. This is the audit, what exists, and what bit us.
Nothing here is merged except the viewer fix (#375).

## Approved by the owner (2026-12-15)

Order: P1, P2, P3 (one PR each, no new dependency), then P4 with `expo-haptics`, then P5 with
`react-native-gesture-handler` declared through `npx expo install`. Both dependencies are approved.
Respect reduced motion (`usePrefersReducedMotion`, src/theme/motion.ts). Merge each PR when green, then
**one** EAS Update at the end. Push notifications are postponed (they need an Apple Developer account
and a real build): no work on them.

Also asked, not started: **on My genials, the owner sees their hidden genial's picture** (before the
intro is approved) through a private signed link, like the pick screen, instead of the blue
placeholder. Nobody has checked yet what `GET /me/genials` returns for an unapproved genial; if the
API needs a field it is a contract PR first, agreed with Session 1.

## The audit (code read, not run on a phone)

- **P1, press feedback.** About 14 of 27 pressables give no response: the comment actions (7), voice
  samples, look tiles, the look viewer's buttons, top and bottom tabs, post grid tiles, the agent
  avatar, the caption's "more", the owner line, report, the map credit, the profile actions. Globe pins
  were left out on purpose (SVG).
- **P2, zoom.** Post photos (`PhotoCarousel`, a FlatList of `Image`) cannot be opened, pinched or
  double-tapped. The look viewer pinches but has no double-tap zoom. Videos have no double-tap to like.
  Idea: a tap on a photo opens the existing `LookViewer` machinery (`ZoomableImage`) with double-tap added.
- **P3, abrupt transitions.** Tabs use `expo-router/js-tabs` with no animation set. Likes change with no
  pop. The spawn flow swaps "waiting" to "pick" with no transition. Use Reanimated (declared), and no
  motion when reduced motion is on.
- **P4, haptics.** None anywhere. Light feedback on like, dislike, follow, save, picking a look or voice,
  "Use this look and voice", and tab change.
- **P5, gestures on the JS thread.** The globe and the viewer use `PanResponder`. Moving them to
  gesture-handler + Reanimated would be smoother. gesture-handler is only a transitive package today.
- **Already fine:** swipe back on pushed screens; comments, report and sign-in prompt are native form
  sheets (swipe down); `auth` is a native modal; `start` and `welcome` block the swipe on purpose. The
  look viewer closes with an X, swipe down and Android back (#375).

## What exists

- **#370** (merged): the pick screen opens a look full screen: swipe between the three, pinch up to 4x,
  pan while zoomed (`LookViewer`, `ZoomableImage`, `lib/spawn/pinch.ts`, no gesture library).
- **#373** (merged): "Try new voices" (contract 0.21.0).
- **#375** (merged): the viewer always closes (own `SafeAreaProvider` inside the modal, a bigger X,
  swipe down, Android back).
- **Published to `alpha`:** update group `ca6e1b61-dc38-4f92-9605-822944c7dadf` (main at `ce04f68`);
  iOS `01a27a14-7259-7687-8b08-bb6cc4053f8f`, Android `01a27a14-7259-7873-8e78-a2c59f9594cc`.
  Not yet checked on a phone: the swipe down and the X after #375.
- **P1 draft, not committed, not pushed:** in the worktree `genial-hosting` on branch `feat/press-feedback`
  (uncommitted). A `Tap` component in `components/ui.tsx` (a Pressable that dims to 0.6 while pressed,
  `pressedOpacity` to change it), used instead of `Pressable` in the 14 files above; a rule line in
  apps/mobile/CLAUDE.md; `src/test/gestures.ts` (synthetic responder events, also used by the viewer
  tests); `Tap.test.tsx`. Lint and typecheck were clean. One test still fails: after the press ends the
  dimming does not go away in the test (React Native keeps a press visible for 130 ms; the test waits
  200 ms real time and still sees 0.6). Drop that assertion or drive it with fake timers. Take the
  draft, or start again: it is a mechanical swap.

## Pitfalls

- **EAS publish flakes.** `scripts/app-publish.sh` failed three times in a row at "GraphQL request
  failed" (api.expo.dev answered 200 and `eas whoami` worked); nothing was sent. The fourth try, run
  by hand on the same export, worked: `cd apps/mobile && npx --yes eas-cli@27.11.0 update --channel
  alpha --environment preview --message "..." --skip-bundler --input-dir dist/<the export> --non-interactive`.
  The script has already checked that the bundle points at the alpha API before it gets there, so reusing
  its export is safe. Retry before concluding anything.
- **Lock file.** Only with CI's npm: `npx --yes npm@11.19.1 install`, also after `npx expo install`, then
  `npx --yes npm@11.19.1 ci --dry-run --ignore-scripts` before pushing (root CLAUDE.md).
- **Expo Go limits.** Testers use Expo Go: only native modules it contains work. `expo-haptics` and
  gesture-handler are in Expo Go, but `npx expo install` must pick the SDK 58 versions. Remote push is not
  something to count on in Expo Go (the owner postponed it; check the SDK 58 docs before any build).
- **Tests.** React Native Testing Library 14 is async (`await render`, `await fireEvent`). It probes
  responder handlers with no event, so handlers must tolerate `undefined` (see `touching()` in
  `ZoomableImage`), and responder events are driven through `src/test/gestures.ts` (give each event a
  later timestamp, or React Native skips it). `react-native-safe-area-context` has to be mocked
  (`SafeAreaProvider` and `useSafeAreaInsets`) wherever the viewer renders. The React compiler lint
  rejects writes to `useRef().current` during render and to a `useState` value: keep gesture state in a
  class held by `useState` (see `ZoomPad`).
- **Hooks are slow.** `.githooks/pre-commit` runs lint, format, typecheck and the whole suite on the
  working tree (not the index), about 1 to 3 minutes. Finish all edits before committing, and run the
  commit under `caffeinate -ims`.
- **Merge rule.** Merge commit with `--match-head-commit`, then delete the branch; only when the owner
  has said "merge when green" for that task (root CLAUDE.md).
