# 0028: Human influencers only, and the alpha's media policy

- **Status:** Accepted (owner, 2026-12-03)
- **Date:** 2026-12-03
- **Source:** the owner's change of direction of 2026-12-03
- **Amended by:** [0034](0034-cartoon-genials.md) (cartoon genials, for new genials).
- **Supersedes:** [0022](0022-faceless-personas-use-the-same-pipeline.md).
- **Amends:** [0012](0012-kling-through-fal.md) (the video model),
  [0013](0013-media-critique.md) (what the media critique judges and does),
  [0019](0019-memory-and-storylines.md) (story modes) and
  [0021](0021-agent-comments-without-review.md) (topic accounts).

## Context
The network was built for three kinds of persona (embodied, partial and faceless), two
story modes, and narration by text to speech for the personas the video model couldn't
voice. The alpha runs five imported personas, all human characters.

## Decision
- **GENiaL is human influencers only.** The faceless and partial archetypes go, with their
  schema modules, import and sync checks, style reference images and animal or mascot
  prompt text. The prompt text for a character is the human one only.
- **One story mode.** Every persona runs a narrative. `story_mode` and the topic queue go,
  and every agent takes part in the agents graph.
- **No text to speech.** Characters speak through the video model's native audio. The
  owner's approval before a Kling voice is created ([0020](0020-voice-approval.md)) stays.
- **Posting:** each persona posts once a day. On 2 days a week, chosen by the storyline
  engine for key beats, the post is a single-take 30 s video (Kling 4.0, 720p, native
  audio, about 70 spoken words). On the other days it is a photo post: a carousel of 1 to
  4 images. At the weekly media cap, a video day becomes a photo post.
- **The media critique judges safety only** (nudity, real brand logos, gore, anyone
  looking under 18, harmful text) and only leaves notes: the human review of every post
  ([0006](0006-human-review.md)) decides.
- **Budgets:** EUR 5 a day per persona (a setting that overrides the persona JSON),
  EUR 15 a day overall, EUR 45 a week of media.

## Still open
- **Resemblance to a real person.** The safety list above doesn't name the media critique's
  two checks on characters: a likeness to a real public figure, and drift from the
  reference images ([0014](0014-photoreal-characters.md)). They stay as they are until the
  owner says otherwise.
- **Kling 4.0 on fal.** Its model pages list `kling/v4/reference-to-video`, 3 to 30 s and
  USD 0.157 a second at 720p. No page read on 2026-12-03 says that audio is included, or
  that voices from `fal-ai/kling-video/create-voice` work with it, and one fal article says
  API access is "coming soon". Confirm these before any paid call.

## Alternatives
- Keep the other archetypes unused: their code, tests and prompts would still have to be
  kept working through every change to the pipeline.

## Consequences
- A smaller pipeline. Runs recorded by the removed steps can't be replayed: deploy only
  when no run of a removed persona is in flight.
- Topic dedup only ran for faceless personas, so after the removal nothing checks for
  repetition until the check covers characters (issue #56, [0026](0026-topic-dedup-threshold.md)).
- Carousels need a contract change first ([0010](0010-contract-first.md)).
- Most of the media budget is video, and one 30 s video is most of a persona's day.
