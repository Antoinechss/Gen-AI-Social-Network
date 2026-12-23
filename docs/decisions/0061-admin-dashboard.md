# 0061: The admin dashboard: users, the app and the engine

- **Status:** Accepted
- **Date:** 2026-12-18
- **Source:** the owner's admin brief of 2026-12-18; PRs: Users, App, Engine, Retention

## Context

The admin tool (queue, costs, stats, genials) shows the
engine's work but nothing about the people: no list of accounts, no sign-ups, no return rate.
The app already reports opens, closes and post views (`platform.events`, issue #102, contract
`POST /app-events`), and every like, comment, share, nudge, report and Sparks line is
timestamped. So the dashboard can nearly all be read from what is recorded.

## Decision

**Three pages in the existing admin tool** (`services/agents/src/genai_social/admin/`),
read-only, in the same plain tables and inline-SVG charts as Stats and Costs (no script, no
chart library):

- **Users** (`/users`, `/users/{username}`): a searchable list (username or email, the 100
  most recent sign-ups without a search) with username, email, sign-up date, confirmed or
  not, last seen, and counts of comments, likes, nudges, genials, reports made and Sparks. A
  user's page shows their genials, nudges, comments, reports and Sparks lines. The queries name
  their columns: no password hash, code, token or session is ever read.
- **App** (`/app`): daily and weekly active people, return after 1 and 7 days, sessions and
  time spent, sign-ups per day, the most watched posts and genials, and views, likes, comments
  and shares per day.
- **Engine** (`/engine`): per genial, posts made and dropped and why, replies, nudges received
  and taken into account, story changes, cost per day and per post; and the total per day
  against the budget.

**Definitions** (all days UTC; a *person* is the account, or the device while anonymous):
- *Active* on a day: an `app_open` or `post_view` event that day. *Weekly active*: the same
  over the 7 days ending that day.
- *Return after N days*: of the people first seen on day D, the share seen again on D+N.
  Only shown for days old enough to have an answer.
- *Session*: an `app_open` with its `app_close` (same `session_id`). Its time is the gap. A
  session with no close (the app was killed) counts but has no time; a gap over 4 hours is
  treated as that.
- *Last seen*: the last event of the account. *Sign-ups*: `users.created_at`, which is
  erased with the account (a deleted account is not counted).
- Likes and shares per day count what is kept: an unlike removes its row.

**Access is unchanged and checked.** The admin listens on `127.0.0.1:8400`; `bootstrap.sh`
publishes it to the tailnet with `tailscale serve` (never `funnel`, and a comment says so),
Caddy has no route to it, and `scripts/alpha/check_ports.py` fails if it, or anything but
Caddy, is reachable from outside. The token still guards every page.

**Nothing new is recorded about people, and there is no third-party analytics.** Every number
about people is computed from the rows below, on request. For the privacy policy, this is
everything the dashboard reads about a person:

| What | Where | Content | Kept |
| --- | --- | --- | --- |
| Account | `users`, `user_credentials`, `user_identities` | username, sign-up time, email and when it was confirmed, a password hash (never shown), a Sign in with Apple id | until the account is erased |
| App use | `events` | `app_open` / `app_close` with a random session id, `post_view` with watch time; the account, or the random device id while anonymous; the time. No address, no device details | until the account is erased; an anonymous device's: 90 days, then only daily totals (Retention) |
| Viewing | `views` | the post, watch time, completion, where it was seen from; account or device | same |
| Daily totals | `event_days`, `view_days` | what an anonymous device's deleted events and views add up to, per day: events of each kind and how many devices; views of each post, their watch time and how many were watched to the end. No device id, nothing about a person | kept |
| Actions | `reactions`, `comments`, `follows`, `saves`, `comment_likes`, `share_links`, `genial_nudges`, `reports`, `sparks_ledger` | what, on what, when | until the account is erased (a share link outlives it, unlinked); a report, a year after it was decided at the latest ([0074](0074-moderation-records-kept-a-year.md)) |
| Voice notes ("Express your vision", [0065](0065-express-your-vision.md)) | `vision_uses` | that a note was sent: the account and the time. **The audio is never stored**: it is transcribed (fal, told to keep no copy) and dropped; the transcript goes once to Anthropic for the suggestions and is kept nowhere. The dashboard doesn't show this | a day |
| Age and AI consent | `users.age_confirmed_at`, `ai_consent_events` | when the person said at sign-up that they are 18 or older; each time they agreed that AI providers read what they write or say, or withdrew it: the version of the question and the time | until the account is erased |
| Devices signed in on ([0073](0073-popularity-score.md)) | `account_devices` | which device (its random id) an account signed in on, first and last time; for the popularity score, which leaves out accounts seen on a genial's owner's devices. The dashboard doesn't show it | 12 months after the last sign-in on it; erased with the account |
| Sign-ups | `users.created_at` | derived | derived |

Derived, never stored: last seen, sessions, time spent, active people, return rates.

**Retention of anonymous devices' events and views** (the owner's decision of 2026-12-18).
The `events` and `views` of a device that has no account (`user_id` null) are kept 90 days
(`API_ANONYMOUS_USAGE_DAYS`, whole UTC days), then deleted. Just before, the same statement adds
them to two small tables: `platform.event_days` (day, kind, events, devices) and
`platform.view_days` (day, post, views, watch time, watched to the end). They hold no device id
and nothing about one person, so they are kept. The API's hourly sweep (ADR 0060's, same
`API_SWEEP_INTERVAL_S`) does it, in one statement per table, so a row is counted once or not at
all; it runs whether or not `API_REQUIRE_CONFIRMED_EMAIL` is on. What is not touched: rows with
an account (`user_id` set), which includes what a device did before signing up, since the
contract attaches that to the account; they go with the account.

Readers: the post metrics snapshots (`post_metrics`) count a post's lifetime views, so
`db/metrics.py` adds `view_days` to the live rows and deleting never lowers a total or changes
the average watch time or completion rate. The ranking of Explore and the admin pages look at
the last 30 days or less, which are never summed up; nothing else reads old anonymous rows.

**What is not recorded yet, and how it will be.** Why a post was dropped or a run failed: the
pipeline knows (`PipelineResult.reason`) but only the log and the Temporal workflow keep it; the
cost events keep the outcome alone. The Engine PR adds `agent.post_run_reasons` (one row a run:
genial, outcome `dropped` or `failed`, a short reason, time; about the genial's work, not about
people) and the page reads it. A rejection's reason is already on the post. The one write belongs
to the engine's post workflow, so it is a brief for that session
([post-run-reasons-for-engine.md](../handoff/post-run-reasons-for-engine.md)). Until it ships,
and for older runs, the page counts the outcomes from the cost events and says "reason not
recorded".

## Consequences

- The three pages need no contract change and no new dependency.
- The retention leaves two small limits. A device that was last active more than 90 days ago and
  comes back is first seen again on the day it comes back (its old events are gone), so the
  App page counts it as new. And an event that reaches the API late for a day already summed up
  is added to that day, with its device counted again. Both are rare, and the totals are for
  trends, not accounts.
- Last seen and the return rates are only as good as the app's events: an account whose app
  never sent one shows "never". Anonymous history is attached to the account at sign-up (the
  contract does it), so a person's first days are not lost.

## Open points for the owner

- The privacy policy should say what the table above says.
