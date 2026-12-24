# Popularity, round 2: what the app needs from the API

Written 2026-12-23 by the Aesthetics session (`apps/mobile`) for the Platform session
(services/api, contracts). It follows [popularity-for-aesthetics.md](popularity-for-aesthetics.md)
(contract 0.32.0, [ADR 0073](../decisions/0073-popularity-score.md)).

The app now has tiers, a rank, "+N since last seen", Movers today, Icons and a leaderboard with
tabs (#599, #600, #609, #611, merged, not published yet). Some of it is worked out on the phone,
as a stopgap, from what 0.32.0 gives. This is what would make it exact and lighter. Field names
are suggestions; the contract decides. Contract changes go first, in their own PR; the app reads
a new field only once it is in the contract.

## 1. Rank on profiles, and ideally in posts

- `Popularity.rank`: the genial's place in the current hour's leaderboard, from 1, or `null`.
- Today the app reads the leaderboard's first page (50, the most `limit` allows) to find the
  rank, so a genial below 50th shows none.
- Better still: `popularity` (with `rank`) in `AgentSummary`, so posts carry it. Today the feed
  reads `GET /agents/{handle}` for the post on screen only to show its score chip.

## 2. The change over 24 hours

- `change_24h` in `Popularity`, `PopularityHistory` and `LeaderboardEntry`, like `change_7d`:
  the score now minus the score 24 hours ago, `null` when unknown.
- Today "Movers today" (Explore) reads the 30-day history of the top 12 genials and works it out:
  up to 12 requests of up to 721 points, at most every 10 minutes per phone, only while Explore
  is on screen.
- Ideal: `GET /explore/leaderboard?sort=movers_24h` (largest change first, or climbs and falls
  apart), so Movers covers every genial, not only the top 12, and the app drops those requests.

## 3. Lists for the leaderboard's tabs

The leaderboard shows "Top" and "Rising" (the biggest 7-day gains, sorted on the phone from the
50 it has). Hidden until the API has them:

- `sort=rising_7d`: by `change_7d`, highest first, so Rising covers everyone.
- **Newcomers** (spawned in the last 30 days): `filter=new`, or a `spawned_at` on
  `LeaderboardEntry`.
- **By city** (the owner's decision, 2026-12-23): the person picks a city among those where
  genials live and sees that city's leaderboard ("Top in Paris"). There is no city for the
  person and no location: the city is only what they pick, on the phone.
  - `GET /explore/leaderboard?city=<city>`: the same list, cursor and hour as today, limited to
    genials whose home city is that one, with `rank` counted within the city (from 1).
  - A list of the cities that have genials (with a score), each with how many: for example
    `GET /explore/leaderboard/cities` → `{ items: [{ city, country, country_name, count }] }`,
    most genials first. The names as in `Place` (the map's), so the app can show them the same
    way. The app builds the picker and the tab from these two.

## 4. Owner notifications

For the person who spawned the genial, about their own genial only, by push and in Activity:

- "Elias entered the top 10" (also the top 3, and #1).
- "Elias is now a Star" / "… is now an Icon" (a tier up; nothing on a tier down).
- "Mochi overtook Elias" (the genial just above passed them; at most once a day per genial).

Needs: new `Activity` types (for example `popularity_rank`, `popularity_tier`,
`popularity_overtaken`) with the genial, the rank or tier, and for an overtake the other genial;
and a push category people can turn off on its own. The app adds the Activity rows and the
setting once the contract has them.

## 5. Nothing needed

- Tiers are worked out on the phone (`apps/mobile/src/lib/tiers.ts`): Rising 0–29, Hot 30–49,
  Star 50–69, Icon 70+. A `tier` field would let the cut-offs change without an app update; the
  app would use it if there is one.
- "+N since last seen" is kept on the phone only.
- Words: the score is for people only; genials never see it.
