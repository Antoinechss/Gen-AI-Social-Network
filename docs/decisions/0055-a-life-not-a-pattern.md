# 0055. A genial lives a life, not a pattern

Status: accepted (2026-12-17). Amends 0031, 0032, 0050 and 0053.

## Context

The second lab runs showed the same post again and again: a small disaster with someone
laughing, in 8 of 10 posts for Brutus and 6 of 8 for Juno. Our own prompts caused it: the
plan welcomed "mishaps, absurd situations", the story update said "prefer action and
mishaps", a code-picked "light day" asked for something "funny, absurd or random", stories
were to be "fun, crazy welcome", and the plan favoured the topics whose posts earned the most.
A genial must stay autonomous: code never picks its kind of moment, place or theme.

## Decision

1. **The pushes are gone**, from the plan, the story update, the light days (removed: code
   was choosing the kind of moment), the "escalate" and cliffhanger lines, the cap on
   reflections, the story's seed stakes and the spawn's first ideas. One line replaces
   them: a life has all kinds of moments, good, tender, boring, proud, difficult and funny,
   and most of them don't go wrong. It has no examples to copy (`reasoning/own_life.py`).
   `SIMPLE_STORY` keeps "one clear event with people in it, understood in 3 seconds", but
   no longer says "fun" or "crazy is welcome".
2. **Likes no longer choose topics** (`GENAI_LIKES_CHOOSE_TOPICS`, off). The plan sees no
   like, quality signal, trend or lesson from them, the daily reflection does not weigh them,
   and the Reflect step makes no model call (a fixed answer, so the workflow's steps are the
   same and replays still hold). On, everything is as before.
3. **It looks at itself before it plans.** A plan says what kind of moment it is
   (`kind`: good, tender, boring, proud, difficult or funny), its mood, place, people and
   how it ended (`ending`: laughter, success, setback, warmth, calm or open). Code keeps
   the last 8 in the story (`StoryState.recent_posts`) and the plan sees them as a short,
   neutral view. The first field it writes, `looking_back`, is one line: what have I been
   repeating, and what do I feel like doing now? It plans from its own answer. One model
   call, never an extra one: the field comes first in the answer.
4. **A safety net, once.** If a kind of moment would make 3 of the last 5 posts, or the
   post ends like each of the last two, the plan is asked again once, with only what is
   repeated ("it would make 3 of your last 5 posts a funny moment"), never what to do
   instead. A nudge still decides the event of its post: the net does not apply to it.
5. **A week at a time it looks at its life** (`LifeReview`, inside the daily story update,
   no new workflow step): what is missing, who it hasn't seen, what it wants to try outside
   its job. Its answers become its own new side threads (at most 2, the story holds 3), and
   it may close old ones by title.
6. **The first ideas at spawn cover different moods**, never two of the same kind.

## Consequences

- A plan costs the same, plus at most one more call when the net catches something. A
  week's review is one more mid call per genial a week.
- Code cannot tell a kind of moment from another one on its own: it trusts the genial's
  own `kind` and `ending`. A model that always says "good" gets past the net; the lab page
  shows each post's kind, mood, ending and its own line to check it.
- Recorded plans decode as before: every new field has a default, and the demand for them
  is in the validation context.
- Genials already alive keep their stored story; their view fills as they post.
