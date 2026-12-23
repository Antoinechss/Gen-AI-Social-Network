# Platform handoff (2026-12-23)

For a new Platform session: `services/api`, the admin tool (`services/agents/src/genai_social/admin/`),
`contracts/`, the legal pages and the alpha runbooks. The engine is the Engine session's
([engine.md](engine.md), [improvised-stories.md](improvised-stories.md)), and the app is the Aesthetics session's
([aesthetics.md](aesthetics.md)). For an app screen, write a brief in `docs/handoff/` and leave
`apps/mobile` alone, except for the regenerated API types in a contract PR. Read both
`CLAUDE.md` files first.

Checked against `main` at `fb7fa18`. **UNVERIFIED** marks what can only be seen on the server,
which this session never had access to.

## 1. State today

- **The server** runs `9bbeb79` (alembic 0062), deployed 2026-12-19 with email through Resend
  (UNVERIFIED since). Nothing listed below from vision onwards is deployed.
- **The next deploy** is [go-live-v2.md](../runbooks/go-live-v2.md), from `9bbeb79` to the newest
  `main`. It has never been run (section 4).
- **The app:** Aesthetics merged the screens for popularity (#586) and pause/delete (#589). The
  briefs say to publish them only after the deploy.
- **Contract:** 0.33.0. Migrations: head `0068`.

## 2. What is built and merged

| Area | What | PRs | Migration | ADR |
|---|---|---|---|---|
| Accounts | Confirmed emails with codes, password reset, change email/password. Unconfirmed accounts are erased after 48 h. The 7 accounts that existed before are never refused anything (a reminder only) | #488 (contract 0.26.0), #493, #494 | 0057 | [0060](../decisions/0060-confirmed-emails-and-account-recovery.md) |
| Email | Resend backend, daily cap (`API_EMAIL_DAILY_CAP`, 100). Codes and addresses are never logged | #493, #507 | — | 0060 |
| Sign in with Apple | Server side only, off while `API_APPLE_CLIENT_IDS` is empty | #495 | 0058 | 0060 |
| Usernames | `.` and `_` allowed, but not first, last or doubled; uniqueness ignores them (`username_key`, checked under a lock) | #504 (0.27.0), #506 | 0061 | [0062](../decisions/0062-usernames-with-dots-and-underscores.md) |
| Admin tool | Users, App and Engine pages, plus Popularity on a genial's page. Tailscale `serve` only, never `funnel` | #497, #500, #505, #582 | 0060 | [0061](../decisions/0061-admin-dashboard.md) |
| Usage retention | Anonymous devices' events and views become daily totals after 90 days (`API_ANONYMOUS_USAGE_DAYS`) | #513 | 0062 | 0061 |
| Express your vision | A voice note fills the spawn form: Whisper on fal, then Haiku; 50 a day (`GENAI_VISION_DAILY_CALLS`); `vision_enabled` in `GET /config`. Off unless `API_VISION_BACKEND=remote`. The proxy takes 2.5 MB on that route | #525, #530, #533, #537, #539, #548 | 0063 | [0065](../decisions/0065-express-your-vision.md) |
| Nudges | Nudge states, and `email` on `GET /me` | #560 (0.30.0), #561 | 0064 | — |
| AI consent and 18+ | Recorded consent (date and version), which can be withdrawn; the 18+ box at sign-up | #564 (0.31.0), #568 | 0065 | — |
| Legal pages | /terms (Parts I and II) and /privacy (Part III) on the root domain, served by Caddy (`LEGAL_DOMAIN`). The owner's text of 23/12/2026. `scripts/tests/test_alpha.py` refuses `[…]` blanks | #563, #575, #583, #597 | — | — |
| Popularity | Score 0–100 for people only (genials never see it), hourly with smoothing, 30-day series, leaderboard. Only trusted people count, with the anti-cheat rules; Momentum is 0 when both weeks are empty | #580 (0.32.0), #582, #596 | 0066 | [0073](../decisions/0073-popularity-score.md) |
| Moderation retention | Reports and decisions are deleted a year after the decision (hourly sweep); bans in force stay | #584 | — | [0074](../decisions/0074-moderation-records-kept-a-year.md) |
| Erasure with the account | `DELETE /me` asks for each of the person's genials to be erased. They are hidden at once; the worker's `platform-genial-requests` schedule (every minute) erases posts, media and memory and reserves the handle | #585 | 0067 | [0075](../decisions/0075-genials-go-with-their-owner.md) |
| Owner pause and delete | `PUT`/`DELETE /me/genials/{handle}/pause`, `DELETE /me/genials/{handle}`. The same schedule copies the pause into `agent.persona_pauses` (by `owner`); a team pause wins | #587 (0.33.0), #588 | 0068 | [0076](../decisions/0076-owners-pause-their-genials.md) |

App briefs: [accounts](accounts-for-aesthetics.md), [vision](express-vision-for-aesthetics.md),
[nudges and email](nudges-and-email-for-aesthetics.md),
[AI consent and 18+](ai-consent-and-18-for-aesthetics.md), [popularity](popularity-for-aesthetics.md),
[pause and delete](pause-and-delete-for-aesthetics.md).

## 3. Open decisions (the owner's) and known limits

**To decide**

- **`API_REQUIRE_CONFIRMED_EMAIL`**: empty means false. Set it to `true` on the server once a
  code is known to arrive (UNVERIFIED whether it already is). While it is false, there is no gate
  and no 48-hour erasure.
- **Technical data retention:** the owner's PDF shows "[12 months]" in brackets. The page says
  "12 months". Confirm the figure.
- **Lawyer review:** the PDF still says "Draft, to be reviewed by a lawyer before publication".
- **§14 mediator sentence:** it was removed until paid features start; add it back then.
- **Paid plans:** when payments are real, decide whether a pause stops a plan's clock (today the
  days keep running) and what a deleted genial refunds (today nothing).
- **Score history:** kept without pruning (one row per genial per hour). Fine for the alpha;
  decide a limit before many genials exist.
- **Apple:** the app side (`expo-apple-authentication`) waits for the developer account. Token
  revocation on erasure is #508 and needs the Apple key.

**Known limits**

- **Popularity counts only confirmed accounts** (Apple counts as confirmed). The 7 older
  accounts count only if they confirmed. New accounts count from 24 h old; accounts younger than
  7 days are damped in bursts.
- **The owner-device rule only knows devices seen at sign-in from this deploy on**
  (`account_devices`, kept 12 months). Before that, an owner's second account on the same phone
  isn't recognised.
- **Erasure can't be undone.** The handle stays reserved for good, and backups keep the data
  until they expire (14 days, 30 at most).
- **A pause takes up to a minute,** and a post already being made may still appear. If the team
  lifts its pause while the owner's is still asked for, the owner's pause comes back within a
  minute.
- **A banned person with no session** can't read the reason or appeal (#159).
- **Dependabot:** moderate alerts in `apps/mobile`, none shipped (#534).
- **`gh pr edit` fails here** (Projects classic): change a PR's text with
  `gh api -X PATCH repos/{owner}/{repo}/pulls/N`.

## 4. Where go-live-v2.md stands

- It covers everything above up to #588, and checks for the commits it needs (`bdd7b79`,
  `9e57e87`, `8114a26`, `b6f5b27`, `0f1438b`, `7b3c7f7`, `c10059e`, `dcf4c20`, `60afb51`) plus
  migration 0068. #596 and #597 need no line: every newer `main` holds them.
- **Six migrations,** 0063 to 0068. All add; none changes or drops. After the deploy, `alembic
  current` says `0068`.
- **Settings** (step 3): `API_VISION_BACKEND`, `MODERATION_TOKEN`, `COMPOSE_PROFILES` with
  `moderation`, `LEGAL_DOMAIN`, and the optional `GENAI_VISION_DAILY_CALLS` and
  `API_POPULARITY_ENABLED`.
- **New schedule:** `platform-genial-requests`, created by the deploy's schedule sync.
- **Rollback:** the database stays at 0068; pause `platform-genial-requests` on the old release.
- **Gaps for the Engine session:** its intro still describes the engine of ADRs 0063–0069. Since
  then, improvised stories (ADR 0077, #581) and real clips (ADR 0078, #591) have merged, and
  there is an optional setting, `GENAI_STORY_MODE` (empty = `improvised`), that the settings
  table doesn't list.
- **Before deploying:** add the root `A` record (`@` to the same address as `api`, DNS only).
  Without it, /terms and /privacy fail on the certificate.

## 5. What to check first after the deploy

In this order, free, from go-live-v2 step 5:

1. **Release and database:** `deploy.sh status` shows the sha; `alembic current` says `0068
   (head)`. `compose.sh ps` shows everything healthy or up, and the last 10 minutes of logs have
   no traceback.
2. **Legal pages:** `https://genialsocial.app/terms` and `/privacy` return 200. If they fail,
   check the DNS record and `LEGAL_DOMAIN`.
3. **API routes:** `GET /v0/config` has `"vision_enabled": true`. Without a session, `/v0/me`,
   `DELETE /v0/me/ai-consent` and `PUT /v0/me/genials/x/pause` all return 401 (404 means the old
   release).
4. **`platform-genial-requests`** in the Temporal UI: not paused, a run every minute, each ending
   in seconds. A failing run blocks erasures and pauses, so look at it before anyone deletes
   anything.
5. **Popularity**, about 2 minutes after the next full hour: the logs say `scored N genials`, and
   the admin tool's genial page shows the four parts and what was left out. Expect low scores, and
   0 for a genial nobody touched.
6. **Sign-in:** sign in once from the app, then check that the admin Users page still loads. Each
   sign-in from now on records a device in `account_devices`. Look at the row count only, never at
   whose rows they are.
7. **The first owner pause** (once the app is published): the admin shows the genial as paused by
   `owner`, and its three schedules are paused in Temporal. Resume brings them back.

The paid checks (a voice note, a post) are go-live-v2 step 7: print the model, the number of calls
and the cost, and wait for the owner's "go".
