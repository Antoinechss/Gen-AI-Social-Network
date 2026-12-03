# 0012: Kling through fal.ai, with our own copies

- **Status:** Accepted, supersedes [0009](0009-kling.md). The owner accepted fal's
  model ids and prices on 2026-12-01. Not used until the live test has passed. Replicate
  isn't confirmed, and has no prices.
  Amended by [0028](0028-human-influencers-only.md): the video model.
- **Date:** 2026-11-30
- **Source:** the owner's request for feat/media-fal

## Context
Posts need real images and videos. A video is the most expensive call we make, takes
minutes, and can fail after it's been paid for. Providers and their models change, and
their file links and voice ids can disappear. fal doesn't recognise a request that's sent
twice.

## Decision
- **Providers:** Kling O3 (720p, native audio) and Kling images, through fal.ai. Replicate is
  a second adapter behind the same interface. `GENAI_MEDIA_BACKEND` chooses between `fake`
  (the default), `fal` and `replicate`. Model ids are in `config/media.toml`, and prices in
  `config/prices.toml`. A backend without prices refuses to start.
- **Never paid twice by accident:** each job is saved in `agent.media_jobs` before it's sent.
  A retry continues the saved job. If we can't tell whether the provider got it, it's never
  sent again, and its worst case stays counted.
- **Our own files:** each generated file is downloaded at once, and posts only store our own
  `media://` URI. Reference images and voice clips are sent from our copies. A provider's
  voice id is only a cache (`agent.media_voices`), made again from our clip when needed.
- **Costs:** every job goes through `PaidCalls.run` ([0007](0007-cost-ledger.md)). The higher
  of our cost and the provider's counts, because fal doesn't fully explain its usage figure.
- **Only the persona's own voice:** if the provider can't use it, the video has no narration.
- **Real media is always checked** by a real model, which sees the image or 5 video frames.
  If they can't be extracted, the post fails.

## Alternatives
- **Kling's own API as the second adapter:** its reference pages couldn't be read on
  2026-11-30, and we don't build from guesses.
- **A provider's SDK:** it would add a dependency, and its automatic retries could pay twice.

## Consequences
- The worker needs ffmpeg.
- On fal, a voice needs a character with reference images. So partial and faceless personas
  have no narration, even if they have a voice.
- Replicate can't fully replace fal. Its documentation has no custom voices and no Kling
  image model, and it only accepts references under 256 KB.
- An uncertain job needs a person ([runbook](../runbooks/media.md)), and its post fails.
- Moving to object storage only means adding another `MediaStorage`: stored URIs don't change.
- The public API still serves placeholders. The admin tool shows the real media.
