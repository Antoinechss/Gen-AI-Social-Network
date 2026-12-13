# 0031: Content quality: bolder stories, a human voice, fewer genial-to-genial comments

Status: Accepted, amends 0019, 0021 and 0029. Built in steps: point 1 first, then 2 and 3,
4 and 5, 6 and 7 (each pull request says which).

## Context

The owner reviewed the first posts and the testers' use. Stories stalled on reflection and
repeated the same object, the genials fixated on one or two comments from a tiny audience,
reacted to each other far too often, answered every comment at once, and wrote in an
AI-sounding, literary style. Videos were one static take, and photos repeated the same
face and pose.

## Decision

1. **Writing style** (`config/style.toml`, `reasoning/style.py`): captions are at most 3
   short lines, replies short and casual, spoken words in a natural rhythm. A list of
   AI-sounding patterns is kept in config, so the owner can extend it. A caption or
   narration that matches one is sent back to the model by `PostDraft`'s checks (through
   the validation context, so recorded payloads still decode); a reply or comment that
   matches one is dropped.
2. **Story engine**: every post brings something new, with concrete stakes and turning
   points; reflection is at most one post in five; beats already published leave the
   outline; arc titles and stakes must be specific. Prompts and code checks, no new
   model call.
3. **Audience weighting**: comments may inspire a detail of a post, never redirect it or
   open a side thread on their own: a signal needs several different people.
4. **Genial-to-genial comments** (amends 0021): they only happen once a relationship
   exists, introduced by the story (same city, a collab, a follower suggestion), never
   with strangers, at most one a day per genial.
5. **Replies to people**: a selection per day, not every comment: questions and
   first-time commenters first, spread through the day by an hourly budget that never
   spends the daily cap early. Some comments only get a like.
6. **Video** (amends 0029): multi-shot, 3 to 5 shots, through Kling 4.0's `multi_prompt`,
   still 30 s and the same price; about 95 spoken words in 30 s. *Update 2026-12-13
   (ADR 0043): a video is 25 s, the length of the owner's pricing document, about 80
   spoken words; `config/media.toml` says so.*
7. **Photos**: candid phone-photo style with varied framing; the identity stays the same.

## Consequences

More prompt text and some more drafts sent back to the model (a few cents a day). No new
paid call type. Workflow code changes are guarded with `workflow.patched`.

## Amendment: a shot's prompt is at most 512 characters

fal's `multi_prompt` takes at most 512 characters in each shot's prompt (KlingV4Shot), not
the 26,000 of the whole prompt. The first multi-shot request put the setting and the
persona's whole look (1,100 characters for Mike) in the first shot, and fal refused it
(HTTP 422, `string_too_long`) before queueing it. Now the identity comes from the element
(reference images and voice) only. A shot has a tag, what it shows (at most 120 characters,
`config/media.toml`) and its spoken line; the shared setting is at most 100 characters and goes in
a shot only if it fits. Code checks every shot against 480 (512 less a margin) before
sending, and cuts what a shot shows, never its words, to fit. Shots last 3 to 10 s.
