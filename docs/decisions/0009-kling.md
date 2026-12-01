# 0009: Kling for video

- **Status:** Superseded by [0012](0012-kling-through-fal.md)
- **Date:** 2026-11-30
- **Source:** PR #19 (`config/media.toml`)

## Context
Video posts need a provider. Media is still fake, and the API serves placeholders. The history doesn't say why Kling was chosen.

## Decision
Plan to use Kling Omni for video. Its limits are already in `config/media.toml` and apply to new drafts: 3 to 15 seconds, 8 by default, with narration of about 2.5 words per second.

## Alternatives
None recorded.

## Consequences
- Drafts already fit the planned provider, and anything that can be checked without the media is checked before paying for it.
- Before it's used, a new ADR must accept it. The client must go through `PaidCalls.run`, its prices must be in `config/prices.toml`, and it must return images from `preview` for the media critique, which has only been tested with fake images.
- To use another provider, change `config/media.toml` and supersede this ADR.
