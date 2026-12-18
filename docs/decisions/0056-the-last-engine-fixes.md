# 0056. The last engine fixes

Status: accepted (2026-12-17). Amends 0050, 0053 and 0054.

## Context

The second lab runs (ADR 0053's follow-up) showed seven things that were still wrong. After
them the engine is locked until a real test says otherwise.

## Decision

1. **Fans can't bring back what the file dropped.** An audience idea that asks for a
   catchphrase, a tic, a signature object, or asks "where is" something is no idea
   (`reasoning/ideas.py`): by words, plus the persona's own catchphrases and signature
   elements. The audience prompt says so too. The owner's nudge is never checked.
2. **No possessive accepts a claim.** A reply with "my sister" or "our family" where the
   genial's definition and facts have no such relative, or "your brother" the commenter did
   not name themselves, is dropped and written again (`reasoning/kin.py`, in the reply
   check). A comment that brings back what someone else raised before ("the sister thing")
   gets that earlier exchange in its prompt, as the same claim coming back.
3. **Captions are the genial speaking.** In the first person, never its own name as if of
   someone else, never a sentence twice (`caption_problems`, in the one redraft of ADR
   0054). Not for knowledge genials, whose captions are grounded.
4. **An idea asked for by 2 people or more** comes before the story, the main arc and
   what a nudge brought in: a post within 2 days. Still after the owner's nudge, and still
   at most 1 post in 3.
5. **A nudge or an idea can't add a family or a past.** The nudge's prompt turns "grew up
   on a farm" into something that happens today; a plan from a nudge or an idea that names a
   relative or a childhood the file and memory don't have is planned again once.
6. **A lost post is planned again once.** The latest post run of a spawned genial was
   dropped less than 6 hours ago, and the one before was not a drop just before: its next
   run starts at the next tick instead of waiting for its slot. It never loops.
7. **The trait check sees clauses and labels** ("Admitting help is hard for me", "Grumpy?
   Maybe."). The lab page counts repeated words over captions and spoken lines only, and
   shows each post's kind, mood, ending and the genial's own line.

## Consequences

- A caption or reply caught by 2 or 3 costs one more call, never a lost post.
- Words, not meaning: an idea that asks for the old duck without the word "duck" or
  "where", or a relative written another way, still gets through to the models' checks.
- A run that was dropped before it spent anything has no cost event, so it is not seen as
  lost and waits for its slot as before.
