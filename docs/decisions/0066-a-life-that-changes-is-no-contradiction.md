# 0066. A life that changes is no contradiction

Status: accepted (2026-12-19). Amends 0019, 0032 and 0063.

## Context

The first two bench runs with seasons (7 days, 6 genials) dropped 19 of 67 posts. Nearly all were
refused by the canon check or the side character check, for what the season was made of: a match that
moved to Friday, a guest who finally said yes, someone early for once. The checks dated from a life
where nothing happened, and some of what they listed ended with "so this is not a contradiction".
The posts that were left were safe ones, and the judge scored every post with nobody of the season
in it 2 out of 5: "the thread goes cold". One genial wrote a season about preparing a dinner, and 9
of its 11 posts were about that dinner.

## Decision

1. **The canon, plan and side character checks give each difference a kind**: identity, past, change,
   habit, new or none. Code keeps only `identity` (another name, job, home, family tie or look) and
   `past` (something that happened is told differently). The other four are what a story is made of.
2. **At most one post in 5 has nobody of the season in it** (`balance.ASIDE_EVERY`). The subject, the
   place and the event still change from post to post: what stays is that someone of the season wants,
   does or hides something in it.
3. **A season is between the genial and someone**, never about preparing, finishing or keeping one
   thing. At most one of its turns is about its own topic, what it can lose is a person, a home, money
   or a good name, and followers know something that someone in it doesn't.
4. A plan about something that had its share is asked again twice instead of once, then kept.
5. **The plan thinks more** (`[step_effort]` in `config/llm_models.toml`: high, same Haiku model). A
   wrong plan costs two or three drafts on the frontier model.
6. A title or a decimal ("Mrs. Alvarez", "7.30") ends no sentence in the narration check. It made
   posts fail for good.

What stays: a comment is never a fact (0050), and a post that contradicts who the genial is, or what
it published, is refused.

## Alternatives

- **No canon check on the posts of a season**: refused. It still catches a wrong name or a past told
  differently.
- **Planning on Sonnet**: kept for later. It would add about USD 1.50 to each 7-day run of 3 genials.
