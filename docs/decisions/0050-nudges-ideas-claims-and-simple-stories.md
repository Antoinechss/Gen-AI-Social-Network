# 0050: Nudges are followed, comments suggest but never tell, and stories are simple

- **Status:** Accepted (the owner's rules of 2026-12-17, for the 5-day test)
- **Date:** 2026-12-17
- **Amends:** [0019](0019-memory-and-storylines.md) (how comments reach a plan, the reply
  check), [0031](0031-content-quality-overhaul.md) (story rules; audience weighting)

## Context

The test is five genials, a photo and a video a day each, and six accounts that comment
and nudge. A genial has to be fun, easy to follow and react well. Today a nudge is a soft
hint the model may ignore, one person's idea is never used, and a comment's claim can
become true: the reply model may agree with it, the check only compares replies with
canon, and the daily reflection wrote the genial's day from the comments and replies
themselves, which the next plans then read.

## Decision

1. **Nudges.** A nudge from the owner that passed moderation is followed by the next post
   not yet planned, in the genial's own way. It may bring something new; it never changes
   what already happened. `GENAI_NUDGE_MODE` is `always` (default) or `soft` (as before).
2. **Ideas in comments** ("cook for your neighbours") may inspire a post. While fewer than
   `GENAI_IDEA_SMALL_AUDIENCE` (20) people commented in the last 7 days, one person is
   enough; from there on it takes `GENAI_IDEA_CROWD_PEOPLE` (3). The idea with the most
   people comes first. At most 1 post in `GENAI_IDEA_EVERY` (3) comes from comments, and
   code counts it, not the model.
3. **Claims in comments** ("remember your sister?") are never true because someone said
   so. The genial never agrees: it jokes, asks or corrects, and nothing stores the claim
   as a fact.
   - The reply prompt says it, and the reply check refuses a reply that agrees with a
     claim its facts and persona don't state, with or without canon. A refused reply is
     drafted once more.
   - The daily reflection is two calls. The genial's day is written without any comment or
     reply in the prompt. Comments go to a second call that can only return suggestions and
     notes about the people who wrote them.
   - No step of a post run reads a comment's words; the reply's words are not kept in the
     memory event that says someone was answered.
4. **Stories** are simple, fun daily life: one clear event with people in it, understood in
   3 seconds. Crazy is fine, obscure is not. The prompts say so without giving examples:
   models copy them into every post.

## Alternatives

- **Only tell the models** that claims aren't facts: one disobedient answer is stored for
  good, and canon is never taken back.
- **A list of forbidden words or patterns** for claims: a claim can be said in any words.
- **Weigh comment ideas in the prompt** ("about one post in three"): a model can't count
  across posts.

## Consequences

- One more cheap call per reply batch when there was no canon, one per refused batch, and
  one per genial a day for the audience.
- A genial can still be talked into something by a suggestion that hides a claim ("tell us
  about your sister's visit"): the lab's watch list and the owner's review are what catch
  it.
- A memory item made from comments before this stays as it is.
- Rules 3, 1, 2 and 4 are built in separate pull requests, in that order.
