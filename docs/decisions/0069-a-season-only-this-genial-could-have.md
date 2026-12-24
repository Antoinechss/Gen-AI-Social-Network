# 0069. A season only this genial could have, and posts a stranger gets

Status: accepted (2026-12-19). Amends 0053, 0055, 0063, 0066, 0067 and 0068. Amended by 0080.

## Context

The owner read iteration 2 of the storyline loop. The stories work: a red line, characters with wants
and flaws, real twists. What didn't:

- Elias is a product engineer in New York, and his season was about a lease. Any genial could have had
  it. The season was told never to be about the character file or the genial's work (0063).
- The fixation cap counted people. An antagonist who comes back is good storytelling; the complaint was
  about details and inputs that take over: a dinner, a dish, an object, one comment's idea.
- The cap trusted what the plan said it was about, and left the story's big moments out.
- Most people see one post, out of order. Posts named people and things only followers knew.
- Elias asked a follower to tell him about a teapot from his own video, and never noticed that Marc
  kept joking about it.

## Decision

1. **The season grows out of who the genial is**: what it does, what it is good at, what it wants to
   become. Its rival and most of its people belong to that world. The character file is never replayed
   as text. Private life (neighbours, friends) is a side thread, and no turn is about it.
2. **Fixation is about situations, not people**: a detail, an object, a place, an occasion or an outside
   input leads at most 2 of the last 8 posts. A person may come back, in another situation. This
   replaces the limits on people of 0068.
3. **A separate reader names what each plan is about** (`PlanPull.about`, Haiku), and the cap counts
   that, the big moments included. Over its share, the plan is made again up to twice. Only a post that
   follows a nudge is left out.
4. **Detours are part of a social account**: a nudge, or one post in 5, can be a small moment beside the
   season. That makes 2 or 3 in 14 posts, as photos, unless only a video is left. This replaces point 1
   of 0068.
5. **Every post works for a stranger**: it pays off by itself and says who each person is. A cheap
   reader who sees only the words (`ColdRead`, Haiku) can send a draft back once.
6. **A reply is written by someone who lived its posts**: it sees the genial's last 12 posts, the last 6
   exchanges with each person, and what a person keeps coming back to, only if the genial's own posts
   say it. A claim repeated is never a running joke (0050).

## How it is measured

The bench's judge follows the same definitions, so its fixation and event scores don't compare with
runs judged before this ADR. `judge` scores a saved run again.

- Fixation: the largest share of posts about one situation, detail, place or input. Never a person.
  The judge groups the posts: counting equal labels failed, as it gave each post its own.
- Events: the share of posts where something changes, without up to 3 detours in 7 days per genial.
- A stranger gets the post by itself: the judge sees that post and nothing else. Target: 4 of 5.
- The main story comes from who the genial is: 1 to 5, with that story in one line.

## Alternatives

- **The season itself chosen by code from the character file**: refused. The genial writes its own life.
- **A fixed place for the context in each caption**: refused. It would become a tic.

## Amendment, 2026-12-19: the world is what the genial does

Iteration 4 still gave Elias, a product engineer, a season about a neighbours' dinner: his three
ambitions are private, and the season grew out of them. The season now gets the genial's `niche` as the
world its goal is in, and private ambitions feed the side thread. A cheap reader (`SeasonRead`) reads
each new season once and sends it back, once, if someone who does something else could have it. The
system prompt no longer says that a genial's work is never what a post is about.
