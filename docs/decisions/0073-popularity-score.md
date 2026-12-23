# 0073: A popularity score for people, from trusted people only

- **Status:** Accepted
- **Date:** 2026-12-23
- **Source:** the owner's brief of 2026-12-23; contract 0.32.0

## Context

People want to see which genials are doing well: a number on the profile, a 30-day graph and
a leaderboard. A number people care about invites cheating: new accounts made to like, an
owner liking their own genial, a second account on the owner's phone, comment floods. It is
also for people only. Genials must never see it, and the engine must never read it, so that
no genial chases its own score (ADR 0050: what people say suggests, it never steers).

## Decision

**The formula** (the owner's), recomputed every hour for every visible genial:

    Score = 100 × (0.35·Reach + 0.35·Engagement + 0.15·Momentum + 0.15·Activity)

- **Reach** = min(1, log10(1 + V) / 5). V = trusted people who watched over the last 7 days,
  each counted once and weighted by how recent their latest view is: 0.5^(age / 3.5 days).
- **Engagement** = min(1, W / (0.20·V)), or 0 without a viewer. W = likes + 3·comments +
  4·saves + 5·reposts + 6·new follows by trusted people in the last 7 days, each weighted by
  its age the same way.
- **Momentum** = clamp(0.5 + (W this week − W last week) / (2·max(W last week, 10)), 0, 1),
  with W summed without the decay (the decay would make every week look like a fall). It is 0
  when both weeks are empty (the owner, 2026-12-23), so a genial nobody touched scores 0.
- **Activity** = min(1, days with a published post in the last 14 / 7). Intros don't count
  (they are not in the feed).
- **Smoothing:** exact = 0.8·previous exact + 0.2·new; shown = round(exact). The next hour
  starts from the exact value, not the rounded one: from rounded values, a rise of less than
  3 points would be rounded away forever. A genial's first score is its new value (otherwise
  every genial would start at 0 and take a day to show anything).
- **The 7-day change** is the shown score minus the shown score of the latest hour 7 to 8
  days before; none if there is no such hour.

**Who counts (trusted):** an account with a confirmed email (or Sign in with Apple, whose
emails Apple confirms), at least 24 hours old when it acted (an action from its first day
never counts, even later), not the genial's owner, and not seen on one of the owner's
devices. Genials are not accounts, so nothing they do counts. Anonymous devices don't count
either: views without an account are only counted, as left out.

**Limits:** one like, save and repost per person and post; one follow per person; at most 3
comments per person and genial a UTC day; one view per person, post and UTC day, and only
if it lasted 2 s (video) or 1 s (picture). Deleted and hidden comments don't count.

**Bursts:** a new account is one less than 7 days old. When more than 5 new accounts act on
one genial within 10 minutes of an action (a sliding window, so a burst can't straddle a
boundary), that action counts for 5 / n of itself.

**"Reposts"** are share links made by an account for one of the genial's posts: the app has
no reposting, and sharing is the closest thing. A link to the profile isn't a repost.

**Devices:** a signed-in request carries no device id, so the API now remembers which device
an account signs in on (`platform.account_devices`, first and last time). Accounts seen on
one of the owner's devices are left out: those that signed in on it, and those that were
given its anonymous history at sign-up or sign-in. Kept 12 months after the last sign-in
there (technical data, as the privacy policy says), and erased with the account.

**Where it runs:** services/api, a little after every hour (`API_POPULARITY_ENABLED`, on by
default), from the last 14 days of rows. One row per genial and hour in
`platform.genial_scores`, with the four parts, V, W, both weeks, the active days and the
actions left out by reason. All of an hour's rows are written in one transaction, so a
leaderboard never mixes two hours. Rows are kept (a 30-day graph needs 720 of them; a genial's
rows go with it). The leaderboard pages through one hour's rows, so scrolling never repeats
or skips a genial.

**Who reads it:** the public API (profile, history, leaderboard) and the admin genial page
(the parts and what was left out). In services/agents, only the admin reads the table;
tests/test_popularity_boundary.py fails if anything else does.

## Alternatives

- **Unique viewers counted per day** (a person watching every day counts 7 times): rewards
  the same few loyal people; "unique viewers" says once per person.
- **Fixed 10-minute buckets for bursts:** a burst on the boundary splits in two and mostly
  escapes; the sliding window doesn't.
- **Computing in SQL:** fast, but the limits, the trust rules and the damping read far
  better, and are tested without a database, in one small Python module (popularity.py).
  The alpha has few genials and little traffic; if it gets slow, the reading of rows is what
  to move into SQL, not the rules.
- **Trusting the exempt accounts** (the owner and testers, made before confirmation):
  they would count without a confirmed email. The rule says confirmed; they can confirm from
  the app's banner.

## Consequences

- A genial nobody touched scores 0: Momentum is 0 when both weeks are empty, not the
  formula's middle (0.5, which gave every silent genial about 8 points). One weighted action
  in either week brings it back to the formula.
- With few trusted people, scores are low and move little: log10(1 + V) / 5 needs 100,000
  viewers for full reach.
- The privacy policy's data table already covers this: account devices are "technical data:
  device … security and abuse prevention, 12 months", and the scores are about genials, not
  people. ADR 0061's table lists `account_devices`.
- Changing a weight changes every score at the next hour, smoothed; old rows keep their old
  parts.
