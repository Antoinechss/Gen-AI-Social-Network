# 0068. Every post earns the next one

Status: accepted (2026-12-19). Amends 0055, 0063, 0066 and 0067.

## Context

Iteration 2 of the storyline loop (7 days, 6 genials) had real stories: lost letters, a Saturday
promised twice, a neighbour who turned out to have sung in a band. But the average stayed at 3.25 of 5
for "would you wait a week for the next one", and three sorts of post explain it:

| Post | Posts | Wait for next | Something changes |
|---|---|---|---|
| Video (the big moments, 0064) | 37 | 3.7 | 92% |
| Photo, between them | 28 | 3.0 | 61% |
| Follows a nudge | 14 | 2.6 | 29% |

Nudge posts left the season for a nice little scene. Up to 9 of 13 posts were about one person, the one
in the way of the season's goal. Replies were good answers, but only 68
of 200 showed that the genial had met the person before, and one called Camille "Jules". 4 of the 5 posts that were dropped for good had a
narration one or two words too long, a one-word sentence, or a plan cut off at 8,000 tokens.

## Decision

1. **A nudge's post is an episode too.** The nudge still decides what happens in it (0055), and it
   reaches someone of the season and changes something between them. It can't be a quiet post.
2. **A season has two lines**: its goal, and something else the genial wants from other people, in
   another part of its life. The turns go back and forth between them. One person leads at most 2 turns
   of a season, and someone who is in 4 of the last 8 posts doesn't lead the next one between turns.
3. **A cheap model reads each plan as a follower** (`reasoning/pull.py`, Haiku): what is different after
   it, what they need to know next, and a score. Under 4 of 5, the plan is made again once, with what is
   missing and never what to do instead. If the reader fails, the plan goes on.
4. **A reply to someone met before says what it comes back to** (`picks_up`), and code looks for it in
   the text. A reply that treats them as new, or uses another commenter's name, is drafted once more.
5. **A video's words that break a rule three times are started afresh, shorter**, instead of losing the
   post. The mid model may write 12,000 tokens, for the plan that thinks at high effort.
6. The continuity check gives each difference a kind, like the other checks (0067).
7. A season is told the names already used in other genials' stories: the same few came back in several.

## Alternatives

- **More turns, so that each post plays one**: refused. A season would last 2 days, and posts need to
  breathe.
- **Planning on Sonnet**: still for later, about USD 1.50 more for each 7-day run of 3 genials.
- **Asking again until the reader is happy**: refused. It costs more, and a post is never lost over taste.
