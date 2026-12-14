# Music under every video, for Session 2 (2026-12-14)

Session 1 (agents) is adding music under every video: ADR 0046. Nothing here changes the contract or
the API; two things are for you.

## What changes for the app

- **Videos have a music bed.** The video file you serve is the one with music mixed in (the genial's
  own voice stays on top). The video without music is kept on our side (never served). Nothing to
  do in the app for the sound itself.
- **Shorter speech.** Posts speak at most about 40 words of 25 s, the intro 24 of 15 s, and the last
  shot of a narrated video has no speech (music only). A video can look a little less "talky" than
  before; no layout depends on it.
- It is **off until the owner turns it on** (`GENAI_MUSIC_ENABLED`, the alpha's setting): until then
  videos are as before.

## The "AI-generated" label (please confirm)

- The contract already says every post carries `ai_generated: true` and the app must show an
  "AI-generated" label on every post. The music model's terms (MiniMax) make whoever publishes the
  output responsible for **clearly labelling AI-generated output**, and allow identifiers or watermarks
  in it, which we never strip.
- Please confirm (a) the label is visible on **every video post and on the intro**, in the feed, on the
  post page and when it is shared, and (b) whether its wording should say that the **music** is AI-generated
  as well (for example "AI-generated video and music"). If (b) needs a contract change, it goes first in its own
  PR, as usual. We do not add a field: `ai_generated` stays "always true".

## Before the app is public

The owner needs written confirmation of the commercial use of the music model's output (ADR 0046,
"Open"). Until then music is for the alpha only.
