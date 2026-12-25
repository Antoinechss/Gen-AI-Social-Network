# 0084: A photo post always shows the genial, and its images avoid props with writing

- **Status:** Accepted (the owner's rule of 2026-12-24, during the 5-day lab); amends
  [0032](0032-media-fix-round.md)
- **Date:** 2026-12-24
- **Source:** the lab ([lab-log.md](../handoff/lab-log.md), fix 6)

## Context

The image check refused 2 of the 3 images of @salome_sf's post of 2026-12-24 (18:37 UTC):
- a laptop's screen with text on it;
- an Apple-like logo on the lid;
- a sticky note with a dollar sign and prices.

Each was made once more and refused again (ADR 0032), and the genial's image was one of them.
ADR 0032 sends a post to review with whatever is left, at least one image, so the post went
with only its scenery.

Two more things helped that happen:
- A post's images all had the same seed, because a seed came from the activity's work key
  (#634). So a second try, with the same prompt and a few more negative terms, could give the
  same picture back.
- One of the photo patterns, a single image with nobody in it, planned a post without the
  genial on purpose.

## Decision

- **A photo post never goes to review without an image of the genial.**
  - If none of its images that show the genial is left after the second tries, the post is
    given up and another one is planned: a retry of the run, within its retries (2) and its
    budget, with the reason fed back to the plan.
  - Its media are new jobs (`PipelineContext.media_round`, parts from round × 100), never
    the last post's stored ones.
  - When the retries run out, the post is dropped.
  - Every photo pattern now has the genial in one image at least: the single image of
    scenery is now a single image of the genial.
- **The second try says what it must be:** each problem's sentence goes into the prompt
  (`FIX_SAY`, where it still fits), as well as its terms into the negative prompt
  (`FIX_AVOID`, as before). For `readable_text`: "No readable text anywhere: a screen is seen
  from behind or switched off, a laptop has a plain lid, and no paper, note or sign has
  writing."
- **Each media job has its own seed**, from its name: the work key and the image's part.
- **The image spec avoids props that carry writing**:
  - a screen is seen from behind or switched off;
  - a laptop has a plain lid;
  - there is no paper, note, sticky note, menu, price tag, sign or slide with writing.

  The story is told with faces, gestures and people. The spec critique treats such a prop
  as serious and asks for a new spec.

## Consequences

- A post that loses the genial costs its images once more (FLUX images, cents each) and one
  more plan. At most 2 more rounds, then it is dropped and counts toward the drops in a row.
- Fewer single-image posts of a place.
