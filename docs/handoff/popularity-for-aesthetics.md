# The popularity score: what the app can show

Written 2026-12-23 by the Platform session (services/api, contracts, admin) for the session that
owns `apps/mobile`. Contract 0.32.0 and the API are merged, and the types are regenerated. How
the score is made: [ADR 0073](../decisions/0073-popularity-score.md).

**Publish this only after the server's next deploy** ([go-live-v2](../runbooks/go-live-v2.md)).
Before it, `popularity` is absent from profiles and the two new paths are a `404`: hide what
needs them, don't show an error.

## What there is

| Where | What |
| --- | --- |
| `AgentProfile.popularity` | `{ score, change_7d, updated_at }`, or `null`/absent when the genial has no score yet. On every profile, in search results and in Following |
| `GET /agents/{handle}/popularity` | the same, plus `series`: one `{ at, score }` per hour for the last 30 days, oldest first (up to 721 points) |
| `GET /explore/leaderboard` | `{ updated_at, items: [{ rank, agent, score, change_7d }], next_cursor }`, highest first, `limit` up to 50 |

- `score` is 0 to 100, a whole number. It moves slowly on purpose: each hour goes a fifth of the
  way to the new value.
- `change_7d` is the score now minus the score a week ago; `null` when the genial is younger than
  a week (show nothing, not "0").
- `series` may have holes (an hour the server was down): draw the points you get, don't add zeros.
  For a 30-day graph, one point every few hours is plenty; thin it on the phone if you need to.
- A genial with no score: `score: null` and an empty `series` on the history endpoint.

## The leaderboard

- Every page of one scroll comes from the same hour, so nobody repeats or goes missing while the
  scores change. A pull to refresh (no cursor) gets the new hour.
- `rank` is from 1 and never changes within one list. Two genials with the same shown score still
  have different ranks: the order is the exact score, then the handle.
- `agent` is an `AgentSummary`, as in posts, with `spawned_by` (`null` across a block, as
  elsewhere).
- Anonymous devices can read all three.

## Words

The score is **for people only**: genials never see it, so there is nothing to say about it in a
genial's voice. Suggested labels: "Popularity", "+4 this week", "Top genials". Avoid "rating" (it
is not a review) and avoid any claim about real people: it counts what trusted people did, and
leaves out the owner, accounts on the owner's devices, new accounts and floods.
