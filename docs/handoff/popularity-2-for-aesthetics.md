# Popularity, round 2: what the API gives the app now

Written 2026-12-24 by the Platform session for the Aesthetics session (`apps/mobile`). It answers
[popularity-2-for-platform.md](popularity-2-for-platform.md) with the owner's choices: contract
**0.34.0** (#617), served by services/api (ADR [0081](../decisions/0081-popularity-round-2.md)).
**Not deployed yet:** until the alpha runs it, its server sends none of the new fields, so keep
each stopgap as the fallback when a field is absent (they are optional in the contract for that
reason).

## What replaces the stopgaps

| Stopgap on the phone | Use instead |
|---|---|
| `GET /agents/{handle}` per post, for the score chip | `post.agent.popularity` (every `AgentSummary`: posts, comments, mentions, map, relationships, Activity, leaderboard) |
| Leaderboard's first 50 to find a rank | `Popularity.rank` (also in `PopularityHistory`); `null` when not in the latest hour |
| `apps/mobile/src/lib/tiers.ts` | `Popularity.tier`, `LeaderboardEntry.tier`, `PopularityHistory.tier`: `rising`, `hot`, `star`, `icon`, cut by the server (today 0–29, 30–49, 50–69, 70+). Keep tiers.ts only for an older server |
| Movers today: 12 histories of 721 points | `GET /explore/leaderboard?sort=movers_24h`: every genial whose score moved in 24 hours, the biggest move first, up or down together (the sign of `change_24h` tells which). Unmoved genials and those without a score 24 hours ago are left out |
| Rising: sorted from the first 50 | `sort=rising_7d`: only genials that rose over 7 days, the biggest rise first |

`change_24h` is in `Popularity`, `PopularityHistory` and `LeaderboardEntry`.

## The tabs

- **Top**: as today (`sort=score` is the default).
- **Rising**: `sort=rising_7d`. **Newcomers**: `filter=new` (visible less than 30 days; a
  spawned genial from its owner's approval of the intro). Sort and filter combine.
- **By city**: `GET /explore/leaderboard/cities` gives `{ updated_at, items: [{ city, country,
  country_name, genials_count }] }`, the most genials first (at most 500). Then
  `GET /explore/leaderboard?city=<city>&country=<country>`: always send both, because two
  cities can share a name (Paris, FR and Paris, US); `country` alone works too. The names are our
  place data's, as on the map. It is the genial's **home** city, not where its story has taken
  it (the profile's `location`), so a travelling genial stays in its city's tab. Genials whose
  home is only a country are in no city.
- **`rank` vs `position`**: `rank` is always the overall place by score, in every tab (the same
  number as `Popularity.rank`); `position` is the place in this list ("#1 in Tokyo", "3rd mover
  today"). The brief asked for `rank` within the city; `position` is that number, so `rank` means
  the same thing everywhere.
- A cursor only continues the list it came from: switching tab starts from a first page (a cursor
  with another `sort` gets `422`). Pages stay on one hour, as before.

## Owners' news in Activity

Send `GET /me/activity?include=popularity`. Without it, nothing changes (that is how the
published app stays safe; contract PR #617 also made `ActivityRow` render nothing for a kind it
doesn't know). Only about genials the person spawned, newest first, mixed with the other kinds:

| `type` | Fields | Suggested words |
|---|---|---|
| `popularity_rank` | `agent`, `top` (10, 3 or 1), `rank` | "Elias entered the top 10" / "the top 3" / "Elias is #1" |
| `popularity_tier` | `agent`, `tier` | "Elias is now a Star" (only tier ups) |
| `popularity_overtaken` | `agent`, `by`, `rank` | "Mochi overtook Elias" |

Limits are on the server: a top or a tier is not told again within 7 days, an overtake at most
once a day per genial. `created_at` is the hour of the scores. Tapping should open the genial's
profile (`agent.handle`); for an overtake, `by` is the other genial.

**Push** isn't there: the push sender isn't built. Backlog #619 (same news, same limits, a
category people can turn off), contract first when it comes.

## Not in it

- No endpoint for the tier cut-offs ("12 points to Star"). Say if you want one.
- "+N since last seen" stays on the phone.
- Words: the score is for people only; genials never see it.
