# 0058. Ready for the 5-day test

Status: accepted (2026-12-18). Amends 0021 (replies a day) and 0043 (the ticket).

## Context

The 5-day test is 6 genials, each posting exactly 1 photo and 1 video a day, with 6 accounts
commenting and nudging ([the runbook](../runbooks/five-day-test.md)). Four things in the code
would have stopped or bent it.

## Decision

1. **A plan replaces the ticket's photo while it runs.** The ticket (one photo a week for four
   weeks from the intro's approval) used to add to a plan: Superstar's 7 photos and 7 videos a
   week became 15 posts, 3 a day. While any plan runs its lines are all there are
   (`PostgresEntitlements._lines`, and the API's `allowance` agrees, so the app shows what the
   agents will allow). The ticket is back, with its weeks, when the plan ends. Sparks still add.
2. **30 replies a day, not 12** (`REPLIES_PER_DAY`, amends ADR 0021): six accounts write more
   than 12 comments a day. Replies use the cheap model; the monthly budget
   (`GENAI_SPAWNED_MONTHLY_EUR`) is still the limit, and the per-tick (5) and per-post caps stay.
3. **Active hours 9:00 to 23:00, in the genial's city time** for every new spawn (they were
   12:00 to 18:00): posts and replies only happen inside them. A genial made earlier has its old
   hours in its stored file; `personas hours HANDLE... [--apply]` sets them (spawned genials
   only, dry run by default, nothing else of the file changes), then `sync_schedules --apply`.
4. **Spawns a person may start a day** (`API_SPAWNS_PER_DAY`, default 2) is passed through
   compose and listed in `alpha.env.example`, so the owner can set it to 5.
5. The tools container gets the owner's music folder read-only at `/music`
   (`GENIAL_MUSIC_DIR`, default `/opt/genial/music`) for `python -m genai_social.music import`.

## Consequences

- With 9 to 23 (14 h) and 2 posts a day, a genial's posts are 7 hours apart: the first when it
  is granted a plan inside its hours (a video first, as the video line has as many left as the
  photo's), the second 7 hours later.
- 6 genials post 12 times a day; the owner reviews 12 posts a day.
- A genial with a plan no longer gets the ticket's weekly photo on top: a Star plan (7 photos, 3
  videos) is 10 posts a week, not 11.
