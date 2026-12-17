# Aesthetics handoff: how the app looks, moves and feels (2026-12-17)

For the next `apps/mobile` polish session. Read `CLAUDE.md` and `apps/mobile/CLAUDE.md` first.
Checked against `origin/main`; anything else says **UNVERIFIED**. Work in your own worktree (this one
was `../genial-polish`). Owner's rules: small PRs, merge when green only when told, publish only
when told (give the update ID and a phone check list), no new dependency without asking, no paid
calls, no native builds, never touch the server.

## 1. State today

- **Live on `alpha`** (confirmed with EAS): group `03029bd2-3c19-4db0-88b3-eb0705d71226`, commit
  `1b22033`, runtime `exposdk:58.0.0`. It has the softer hold preview (#420), city alone (#418),
  the 15 s read timeout (#412) and everything before them.
- **Merged, not published:** nothing in the app. `apps/mobile` and `contracts` on `main` match that
  commit; later merges are server code.
- **Left over** (ask before deleting): no open app PR (Dependabot's #259 and #423 to #428 are not this
  area). `../genial-hosting` (`feat/press-feedback`) holds an **uncommitted** draft that #384
  already shipped. Untouched, not this work: branch `chore/demo-week-budgets`, remote
  `screenshots/*`, local `backup/*`, other worktrees (clean).

## 2. Map of the app (`apps/mobile/src/`)

| Screen | Main file | Built from |
|---|---|---|
| Home (For You, Following) | `app/(tabs)/index.tsx` | `FeedPager`, `FeedItem`, `Layer`, `lib/feedCache.ts` |
| Explore | `app/(tabs)/explore.tsx` | `PostGrid`, `AgentRow`, `Layer` |
| My genials | `app/(tabs)/genial.tsx` | `spawn/MyGenialPage`, `spawn/Turntable`, `ImageViewer` |
| Activity, My account | `app/(tabs)/activity.tsx`, `me.tsx` | `ActivityRow`; lists in `app/me/` |
| Genial profile | `app/agents/[handle].tsx` | `PostGrid`, `ImageViewer` |
| Post, feed from a grid, comments | `app/posts/[postId]/`, `app/agent-feed.tsx` | `FeedPager`, `PhotoCarousel` |
| Map | `app/map.tsx` | `map/Globe`, `map/PlaceRow`, `lib/map/` |
| Spawn, first launch | `app/spawn-flow.tsx`, `start.tsx`, `welcome.tsx` | `spawn/*` |
| Over every screen | `app/_layout.tsx` | `HeroOverlay`, `PostPreview` |

**Reuse:** `Tap`, `Button`, `IconButton`, `ErrorState`, `EmptyState` (`components/ui.tsx`),
`Skeleton`, `Photo`, `ImageViewer` (the one full-screen viewer), `lib/haptics.ts`, `lib/useTaps.ts`
with `HeartPop`, `lib/preview.ts`, `lib/hero.ts`, colours from `theme/tokens.ts`.

**Motion values** (every motion checks `usePrefersReducedMotion()`):

| What | Value |
|---|---|
| Press spring (`lib/usePressSpring.ts`) | in: damping 20, stiffness 420; out: 11, 320 |
| Hold preview (`PostPreview`) | wait 350 ms; mass 4, stiffness 750, damping 95; fade 140 in, 100 out |
| Viewer (`spawn/ZoomableImage`, `lib/spawn/pinch.ts`) | zoom 220 ms, max 4x, double tap 2.5x; closes past 120 pt or 0.8 pt/ms |
| Photo fade; grid tile into post | 180 ms; grow 300 ms then fade 140 ms |

## 3. Run, test, publish

```sh
cd apps/mobile               # against the mock (apps/mobile/README.md)
npm run mock                 # terminal 1
npm start                    # terminal 2, press i or a

scripts/dev-up.sh            # real local API, from the repo root (README.md)
scripts/app-sim.sh           # --clear if the app looks stale
scripts/dev-down.sh

# before saying done, in apps/mobile (apps/mobile/CLAUDE.md)
npm run lint && npm run format:check && npm run typecheck && npm test

git config core.hooksPath .githooks       # once per clone
scripts/e2e.sh                            # e2e/README.md: these flows have never been run
scripts/app-alpha.sh                      # your own phone; --tunnel on another network
scripts/app-publish.sh "what changed"     # publish, from an up-to-date main
```

Publishing needs `cd apps/mobile && npx --yes eas-cli@27.11.0 login` once
(`docs/runbooks/alpha-testers.md`). To see what is live, in `apps/mobile` (run today, not in the
docs): `npx --yes eas-cli@27.11.0 update:list --branch alpha --limit 4 --non-interactive --json`.
Lock file: CI's npm only (`npx --yes npm@11.19.1 install`). New packages: ask, then
`npx expo install <pkg>`.

## 4. Feel rules checked on the owner's phone

| Wanted | Rejected |
|---|---|
| A genial's picture shown whole | Cropped to fit its frame |
| My genials: one horizontal carousel, one picture at a time, dots, small label | Angles stacked vertically |
| Tap opens the viewer on that picture; zoomed, a drag pans; pull down closes; keep the X | Closing only with the X |
| The page stays put when picture links refresh | |
| Hold preview "feels great"; ratio 0.85 to 0.9, same opening speed, no bounce on close | "A bit too bouncy" |
| Map opens with zero genials; a failed or unanswered request shows Retry | An endless spinner |
| Press feedback, instant loading (wave 1) and motion (wave 3): OK | |

Also decided: a place shows **the city alone** ("New York City"), the country only with no city.
Reads time out after about 15 s; uploads, spawn and plans keep their own limits; never auto-retry a
request that writes or costs money.

## 5. Traps

- **Expo Go** has only the native modules it ships. No shared-element transitions, so grid-to-post
  is done in JS. Remote push in Expo Go: **UNVERIFIED**.
- **A `Tap`/`Pressable` around a gesture surface broke pull-down and pinch.** Use a tap gesture.
  Every `Modal` needs its own `GestureHandlerRootView`. Keep gesture-handler at Expo's version
  (`~3.3.0`, v3 hooks API).
- **Springs bounce more than they look:** Reanimated adds mass 4 when you set only damping and
  stiffness. Ratio = damping / (2·√(stiffness·mass)).
- **Jest:** after `fireGestureHandler`, call `jest.advanceTimersByTime(0)`; hidden views need
  `includeHiddenElements: true`; a few tests failed once in a loaded full run and passed on rerun.
- **Timeouts:** a read that gives up (`RequestTimeout`) is not retried. Show the error screen only
  when there is no data, so cached content stays.
- **Private picture links last ten minutes:** refresh with `useKeepLinksFresh`, cache by file name
  (`stableKey`). `avatar_url` is a square crop: the large view takes `picture_url` first.
- **Publish flakes** ("GraphQL request failed"): retry. To reuse the export, in `apps/mobile`:
  `npx --yes eas-cli@27.11.0 update --channel alpha --environment preview --message "..."
  --skip-bundler --input-dir dist/<the export> --non-interactive`.
- **Git:** hooks run the whole suite (minutes). Merge refused as behind:
  `gh pr update-branch <number>`, wait for `gate`. A guard hook blocks `rm`: do not work around it.

## 6. Open items

- **Never confirmed on the phone (UNVERIFIED):** the softer preview (#420), city alone (#418), the
  timeout (#412), double-tap like, the post photo viewer, haptics, grid-to-post grow, scroll
  position kept, tap-the-tab to scroll up, globe turn and pinch (#403), Reduce Motion, **Android**
  (never tried, #177).
- **Left from the audit:** the globe still draws on the JS thread; the pin card is not a draggable
  sheet (backlog); push notifications postponed (they need a real build); some rows use a styled
  `Pressable`, not `Tap`; globe pins have no press feedback on purpose.
- **Server (engine session):** Elias showed "United States" because its row lost the city. #419
  fixes that and adds a repair command (`docs/runbooks/spawn-go-live.md`): deployed and run?
  **UNVERIFIED**. No app change needed. Older genials get a whole profile picture only after
  `genai_social.spawn.pictures --go` (same runbook): run? **UNVERIFIED**.
- **Asked in `home-city-for-session-2.md`:** the app sends "City, Country" picked from a fixed list
  (`lib/spawn/cities.ts`); typed text can't be submitted. A real city search needs a contract change.
