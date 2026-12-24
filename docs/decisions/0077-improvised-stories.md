# 0077. Improvised stories: a brief, three candidates and a judge

Status: accepted (2026-12-23). Replaces 0063, 0071 and 0072 for planning; amends 0019, 0050 and 0055. Amended by 0080 and 0081.

## Context

The owner read every post of the two 14-day finals by hand: they read as written in advance, and they aren't
interesting to follow. A season writes its turns before any post exists, so each post plays a step of a plan instead
of answering what just happened. "Wait for the next" stayed at about 3.3 of 5 from iteration 2 to the finals.

## Decision

1. **No pre-written season.** No turns, no outline. A genial keeps one line of what it wants deep down (written once,
   from its file, then never changed by the model), and every post is improvised from where things stand.
2. **A memory brief, rebuilt after every post.** One mid call writes it, before the next post is planned, from the
   previous brief, the posts published since and the canon: who the genial is (2 lines), its deep want, its situation
   (where, with whom, what is at stake now), the people (one line each and where things stand), at most 3 open threads,
   the last 5 posts in one line each and the facts that changed. Code adds what can't be the model's: the nudge in
   play and what the audience reacts to, from numbers only (likes, comments, saves and completion of the genial's own
   posts, never a comment's words: 0050 holds). The plan is written from the brief and the identity canon only.
3. **What people care about.** The plan's rules name love, breakups, family, relationships, money and debt, work,
   sport, competition and rivalry, as what people stop for. That replaces 0055's rule that no prompt names a theme to
   prefer, on the owner's direction. Still no example phrases and no example stories in a prompt.
4. **Best of 3.** One call writes three different next posts from the brief; a reader marks each for how much it makes
   a viewer want the next one and whether a stranger gets it in 3 seconds, and code keeps the best. The full plan is
   written for it, and every earlier check of the plan, the words and the media still runs.
5. **Nudges are private.** The owner's nudge is played within 1 or 2 posts as something that happens in the genial's
   life; no post or reply says that anyone asked for it. If the first post only starts it, the brief says what is
   left and the next post plays it; never a third. What it changed becomes canon like any published fact, and the
   past stays.
6. **The daily reflection writes no story any more.** Its day summary and its notes on commenters stay.

`GENAI_STORY_MODE=seasons` keeps the old planning until the new one has been measured; the code of seasons goes once
it is gone from the server.

## Consequences

- About 3 more mid calls per post (the brief, the candidates and the reader): about USD 0.01.
- 0072's caps on the season's subject have no subject left: the cap on a situation that comes back (2 of the last 8)
  stays, through the brief and the checks.
- A story can wander. The deep want is what holds it together, and the owner reviews every post.

## Alternatives

- Keep seasons and write fewer turns ahead: the posts would still play a plan.
- One plan per post, without candidates: the finals showed that one try is a lottery.
