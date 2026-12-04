# 0013: Media critiques on Sonnet, with checks that code enforces

- **Status:** Accepted.
  Amended by [0028](0028-human-influencers-only.md): safety checks only, as notes.
- **Date:** 2026-12-01
- **Source:** the owner's request, after the first live media test (PR #30)

## Context
In the first live media test, Haiku accepted both results with no issues. In the video, the
comet's head leaves the frame and only its tail is left. In the image, the comet is a solid
shape instead of line art, and its head looks like an eye.

The critique runs after the media is paid for. If its worst case doesn't fit in what's left
of the budget, the call is refused and the post is dropped. On Sonnet, with 5 frames, the
old limits would have reserved about $0.14. An 8 s video ($0.896) leaves about EUR 0.10 of a
EUR 1 daily budget, before the post's text costs.

## Decision
- **Sonnet** (the frontier tier) makes the media critique.
- **Evidence first:** the model describes each image, then makes three checks, with
  evidence: the subject stays in frame, the style matches the spec, and there are no
  unintended shapes. If one fails, **code** rejects the media, even if the model accepts it.
  The stored critique's format doesn't change.
- **A smaller worst case:** images whose largest side is known are counted with Claude's
  documented formula, and the critique's output is capped at 4,000 tokens. It reserves less
  than $0.07.
- Bad media that got through is kept in `services/agents/tests/media_critique_cases/`.

## Alternatives
- **Haiku with the new checks:** cheaper, but the owner chose Sonnet. It wasn't tested.
- **Letting the model decide overall:** it could still accept media that failed a check.

## Consequences
- Critiques cost more than on Haiku ($0.0006 for 5 frames), but far less than a video.
- A stricter critique can reject good media, and each regeneration is a new paid job. There
  are no known-good cases yet, so we can't measure how often.
- A critique can still be refused if a persona has less than its worst case left. Nothing
  sets that amount aside before the media is paid for.
- The model only sees 5 frames, so it can miss a problem between them. Human review stays
  necessary ([0006](0006-human-review.md)).
