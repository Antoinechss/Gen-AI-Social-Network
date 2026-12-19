# Nudge states and the account's email: what the app can do now

Written 2026-12-19 by the Platform session (services/api, contracts, admin) for the session that
owns `apps/mobile`. Contract 0.30.0 and the API are merged, and the types are regenerated.

**The server has them only after its next deploy** ([go-live-v2](../runbooks/go-live-v2.md)).
Until then an app published today gets no `nudge` from the POST, no `email` on `/me`, and a `404`
from the new GET. Treat all three as "not there yet" and keep today's screen.

## 1. Following a nudge

`POST /me/genials/{handle}/nudges` now answers `NudgeSent`: the Sparks as before, plus `nudge`
(`id`, `text`, `state`, `post_id`, `created_at`). Pass the handle and `nudge.id` to the filming
screen. A retry with the same `Idempotency-Key` returns the same nudge.

`GET /me/genials/{handle}/nudges` returns `{ items }`: your last 20 nudges to that genial, newest
first. Find yours by `id`. It also survives an app restart, so My genial can show the latest
one (`items[0]`) while it isn't `posted`.

| `state` | It means | Suggested screen (`Sent`, `Filming`, `Posted`) |
| --- | --- | --- |
| `sent` | it waits for the genial's next post | step 1: "Your idea is waiting for Name's next post." |
| `taken` | that post is being written around it | step 2: "Name is working on your idea…" |
| `filming` | its photo or video is being made | step 2: "Your idea is being filmed…" (today's title) |
| `posted` | published | step 3, and "See the post" to `/posts/[postId]` |
| `dropped` | it won't be posted: the genial was archived | no steps: "This one won't be filmed." |

- **It can go back** from `taken` or `filming` to `sent`: that post didn't make it, and a later
  one takes the idea up again. Show it as waiting, not as an error.
- **It is slow:** hours to days, with a long wait in `sent`. Refetch on focus and every 30 s or so
  while the screen is open; don't promise a time.
- `post_id` can be `null` on a `posted` nudge (sent before this existed, or the post was removed):
  show step 3 without the button.
- `dropped` happens only when a genial is archived. A nudge is never given up otherwise, and no
  Sparks come back.
- `useNudge` puts the whole answer in the `sparks` cache; take `nudge` out first.

## 2. The account's email

`GET /me` (and the other answers that are `Me`) has `email`: a string, `null` for an account with
no address, or absent from an older server. It is the person's own address: show it on Manage
account and the confirm-email screen, and keep it out of logs and analytics.

## 3. One wording

`docs/runbooks/alpha-testers.md` now says "Spawn a genial", like the app. `apps/mobile/README.md`
still says "Spawn my genial" in two places (the flow's heading and My account's list): yours to
update.
