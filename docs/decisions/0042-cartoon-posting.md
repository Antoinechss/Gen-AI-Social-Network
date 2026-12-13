# 0042: A cartoon genial posts in its own style

- **Status:** Accepted (docs/plans/spawn-wiring.md, PR 5b)
- **Date:** 2026-12-13
- **Source:** the owner's queue after the spawn import; amends [0033](0033-raw-look-post-processing.md) and [0034](0034-cartoon-genials.md)

## Context

The posting pipeline was written for photos of people: its prompts ask for a phone-camera look,
code adds "no CGI, no 3D render" to every negative prompt (ADR 0032), and every file gets the raw
look (ADR 0033). ADR 0034 said a cartoon genial isn't posted by the agents until this is solved.

## Decision

- **A client in front of the media client** (`spawn/cartoon_media.py`, built by `build_media` for fal)
  sends everyone else's files to the plain client, untouched, and a cartoon genial's through the spawn
  style step: its **images** by the trained LoRA's template, trigger word and negative prompt, on FLUX 3
  Klein's LoRA endpoint (ADR 0034, docs/plans/style-lora.md); its **videos** by Kling from its reference
  images as always, with the style's line in front of a single take. The pipeline's own negative
  additions (the raw look's, "no 3D render") are replaced by the style's.
- **No raw look on a cartoon** (ADR 0033, 0034): the cartoon clients use `CartoonFrames`.
- **The model is told so**: for a cartoon genial the drafting prompts say "a painted cartoon still,
  the style is added by code, never describe a camera, film or grain" instead of the phone-photo
  style, and a framing that has a phone held at arm's length is swapped.
- **No reference images on a cartoon image**: the LoRA's edit endpoint has no price of its own yet (the
  owner keeps it off the live path), so a picture of the character rests on its description and the LoRA.
  The media critique still compares it with the references. A video uses the references as always.
- **No weights URL, no cartoon post**: the style is made when the first cartoon file is asked for, and
  without `GENAI_STYLE_LORA_URL` that file fails (`StepFailed`, nothing is paid) while the other genials
  post as before.
- **Schedules and entitlements stay separate** (PR 5c): a cartoon genial is `paused` and has no schedule
  until its owner has a ticket or a plan.

## Consequences

- A cartoon image costs USD 0.035 (FLUX at up to 1 megapixel).
- A cartoon's character is less constant across images than with references: the owner's review of
  every post (ADR 0006) is the check during the alpha.
- `services/agents/CLAUDE.md` gets one rule: files of a cartoon genial go through `CartoonMedia`.
