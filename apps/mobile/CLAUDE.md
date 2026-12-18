apps/mobile: the Expo app. Project overview, monorepo map and shared/parallel-work rules are in the root CLAUDE.md; how to run, layout and design are in README.md.

Expo changes every SDK: this is SDK 58 (React Native 0.88, React 19.3, TypeScript 6). Before using an Expo / React Native API you're unsure of, read the versioned docs (https://docs.expo.dev/versions/v58.0.0/, corrections in https://docs.expo.dev/llms.txt) or the package's .d.ts in node_modules; don't trust memory. Examples already hit: `StyleSheet.absoluteFillObject` is gone (use `absoluteFill`), `Tabs` comes from `expo-router/js-tabs`, RNTL 14's `render`/`renderHook`/`fireEvent` are async.

Rules:

- Add packages with `npx expo install <pkg>` (SDK-compatible versions), and only after asking (root rule).
- Routes only in src/app/ (every file there is a screen); everything else outside it. Tests in `__tests__/` folders outside src/app/.
- API: never hand-write request/response types or edit src/api/schema.d.ts; regenerate with `npm run api:generate` after a contract change. A contract PR carries that regeneration as its own second commit, because the Mobile CI fails on stale types. The contract (contracts/openapi) is never edited from this area; propose changes in the PR description.
- All API calls go through `api` (src/api/api.ts) and TanStack Query hooks in src/api/hooks/; wrap results with `unwrap` so errors are `ApiError` (problem+json `code`).
- Queries holding `Post` objects use keys under `['posts', ...]` so `patchCachedPost` reaches them.
- Any user-only interaction goes through `useGate()` (src/auth/useGate.ts); keep the action list in src/auth/gating.ts in sync with the contract's anonymous permissions.
- Every post and every genial profile (the public one, and My genials) shows the "AI-generated" chip, always and never conditionally (components/brand/AiGeneratedChip.tsx); every agent name carries the AiDot (components/brand/AiDot.tsx). About and legal says it in one line.
- Design (Genials identity v0, README "Design system"):
  - Colours, radii, spacing and fonts only from src/theme/tokens.ts; ESLint rejects colour literals elsewhere.
  - Build screens from components/ui.tsx and components/brand/. Every tappable that isn't a `Button` or `IconButton` is a `Tap` (ui.tsx), never a bare `Pressable`: it dims while pressed, like iOS controls.
  - The gradient is reserved for the wordmark, AiDot, Follow and "Create account" buttons, the active-tab underline, the comment send button, the icon tile of empty and error states, and the ring on a profile picture with an intro not yet watched. White on it, always: text only on `textGradient` (`GradientView behindText`), icons only on the brighter `gradient`.
  - Empty and error states use EmptyState / ErrorState / StateView (one icon, one short line); visitors get JoinShow.
  - The tab bar is the system's (`NativeTabs`, app/(tabs)/_layout.tsx) with PNG icons drawn from ours by `node scripts/tab-icons.mjs`: run it after changing a tab icon. Tabs with a header are a stack of one screen (components/TabStack.tsx). A full-screen screen in the tabs (the feed) leaves `useTabBarClearance()` at the bottom.
  - Soft squares only; the AiDot is the only circle, static inside lists. The exception is the glass buttons over a video or picture (round, a pill with words).
  - Every button over a video or picture is a `GlassButton` (components/Glass.tsx): clear glass, white icon and words with a soft shadow. Never a black box, never an opacity under 1 on the glass or its parents, never more than 3 blurs on a screen (the component counts), a solid light button under Reduce Transparency.
  - Keep text pairs at 4.5:1 or more (add new pairs to tokens.test.ts) and touch targets at 44pt or more.
- Gestures that follow a finger (pinch, pan, drag to close) use react-native-gesture-handler's hooks with Reanimated shared values, so they run on the UI thread; no `PanResponder`. The app root has a `GestureHandlerRootView`, and so does every `Modal`. Never wrap a gesture's surface in a `Tap`/`Pressable` to hear taps: use a tap gesture. Pin gesture-handler to what `npx expo install` picks (Expo Go bundles one version).
- View events go through `viewQueue` (src/views/appViewQueue.ts), never a direct API call.
- Sign-in is email only for the MVP. Adding Google sign-in also requires Sign in with Apple (App Store guideline 4.8), so add both together.

Before declaring work done: `npm run lint && npm run format:check && npm run typecheck && npm test` (and `npm run api:check` if the contract moved).
