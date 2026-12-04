# 0015: The API serves our media from the agents' folder

- **Status:** Superseded by 0018
- **Date:** 2026-12-01
- **Source:** issue #29

## Context
[0012](0012-kling-through-fal.md) keeps our own copy of each generated file, and posts only
store `media://<name>`. The public API showed placeholders. It must now show the real
files, but only for published posts. The contract also needs each file's length, aspect
ratio and, for videos, a still image, none of which is stored.

## Decision
- services/api reads the same folder as services/agents (`API_MEDIA_DIR`) and never writes
  to it. It serves `/media/<name>` itself, outside `/v0`, after checking that a published
  post shows that file. No token: the file's name is random, and players load URLs alone.
- It reads size and length with ffprobe, and makes a video's still image with ffmpeg when
  first needed, into its own folder. The owner accepted ffmpeg as a requirement of the API.

## Alternatives
- **Store these details when the agents save the file:** needs a migration and a change to
  the pipeline. Still possible later.
- **Parse the file headers ourselves:** no ffmpeg, but no still image from a video.
- **Serve the folder as static files:** anyone with a name could load pending or rejected
  media.

## Consequences
- Both services must run where they can read the same folder. Moving to object storage
  means a second implementation on both sides.
- The API needs ffmpeg. Without it, posts show placeholders.
- The first request that shows a new video waits for its still image. After a restart,
  each file is read again.
- A removed post's files can stay in caches for up to an hour.
- Serving files uses the API process, which a CDN should take over at scale.
