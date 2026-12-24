# 0053. What the first lab run changed

Status: accepted (2026-12-17). Amends ADR 0050. Amended by 0080.

## Context

The first engine lab run (five days, one genial, real text models, USD 0.499) was a good
base, and showed where the story lost its thread. The owner asked for the fixes below.
All are rules in code: a prompt alone did not hold in that run.

## Decision

1. **What a nudge brings in comes back.** A published post that followed a nudge (in
   `always` mode) opens a follow-up in the story state (at most 3 are open). From the next
   day the plan comes back to the oldest one that is due, then every other day, so always
   within 3 days. The post that gives it its ending closes it, and the second return is its
   ending in any case. A nudge still comes first; a follow-up comes before an idea from the
   comments and before the outline. The topic repeat checks let it through. A run's last try
   does without it.
2. **No accessory and no side character in every post.** Each plan lists the other people,
   animals and props it shows; publishing counts them, with the signature items the post's
   words name, over the last 5 published posts. One that was in 3 of them is left out of
   the next post, also of the character's description where the phrase cuts cleanly. What
   the post must be about (a nudge, a follow-up, an idea, the outline's beat) is never left
   out. Signature items are optional: code no longer adds them to any generation prompt,
   and the media critique no longer holds an image to them.
3. **Replies vary, invent nothing and remember the exchange.** Code compares a reply with
   the last 10: a first word already used twice, or a fifth question ending, is drafted
   again once (and a tired "Ha," that stands alone is cut). The reply prompt and the reply
   check refuse any new fact (name, place, time, number, event), and code refuses a clock
   time or a titled name that nothing it was made from says. Each commenter's messages of
   the last 7 days, and what was answered, are read from the platform and the reply log
   when replies are drafted, shown as claims and stored nowhere else, so a deletion needs
   no new step.
4. **The main story leads at least 1 post in 3, and a plan is not a memory.** Publishing
   counts the posts since one served the main arc. After two, the next post serves it: a
   follow-up or an idea from the comments waits, and a nudge is taken with it. The story
   update, the plan and the canon extraction are told that what is planned or mentioned
   has not happened, and code empties a side thread's note that tells an unpublished
   outline item.
5. **A post is not lost to a cover or a slow provider.** The text critique no longer
   rejects a photo post because an image (the cover included) has nobody in it, when
   another image carries the hook. In a post run, a step that calls a model is tried up to
   6 times over about 20 minutes instead of 3 times in 3 seconds.
6. **A day's summary tells that day.** The daily reflection is given the life events
   logged since its own lookback, not every one there ever was.
7. The lab genial no longer starts with an idea that copies the owner's example.

## Consequences

- A follow-up takes a post from the outline: the main story moves a little slower.
- The model decides what an ending is; code only decides when one is due.
- A story marked stale (something it was made from was deleted) drops its follow-ups.
- A genial's look in pictures comes from its description and references alone: a signature
  item appears only when a post's words name it.
- A side character the plan names differently each time can slip past the count.
- A reply that only sounds like the latest ones is never dropped for it: it can stay alike
  if the second draft is no better.
- A provider outage holds a post run, and its claim, for up to about 20 minutes per step.
  Each attempt still passes the budgets.
