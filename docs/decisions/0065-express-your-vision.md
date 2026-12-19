# 0065: "Express your vision": a voice note fills the spawn form

- **Status:** Accepted
- **Date:** 2026-12-19
- **Source:** the owner's brief of 2026-12-19; PRs: the contract (0.28.0), then the API

## Context

The spawn form ([0030](0030-spawn-a-genial.md)) has eight fields to type on a phone. Many people find it
easier to say who they imagine. Speech has to be transcribed and then sorted into the fields, which
is two paid calls on text from a stranger. Only the worker, the one-off commands and the moderation
service hold provider keys and write the cost ledger; the API, which faces the internet, holds none.

## Decision

**`POST /spawn/vision`** takes the audio as the request body (`.m4a` or `.aac`, at most 2 MB, 10 to
30 s) and answers with the transcript, a suggested value per form field and the fields it couldn't
fill. It creates nothing: the person reads the suggestions, edits them and sends the form, which is
judged as before ([0038](0038-spawn-moderation-kind.md)).

**The paid calls run in the moderation service** (`POST /v1/vision`, the same token, internal
network only), not in the API: it already has the Anthropic key, the ledger and the budget, so the
keys stay away from the internet-facing service. It gets the fal key too. First fal's Whisper
(`fal-ai/whisper`, step `VisionTranscription`), then one Claude Haiku call (the `cheap` tier, step
`SpawnVision`). The prompt asks for only what was said, in English, nothing for a real person or a
minor; then code keeps only what the form can take (lengths, an age of 18 or more, no links,
addresses, phone numbers or handles). The limits are the form's character limits: there are no
word limits anywhere.

**Audio is never stored.** It is held in memory for the request: the API never writes it (it reads
the body itself, so no framework spool file), the service sends it inside the request to fal as a
data URI, with `X-Fal-Store-IO: 0` so that fal keeps neither the audio nor the text. The transcript
and the suggestions are stored nowhere, logged nowhere and not traced (Langfuse gets the call's
model, step, units and cost only).

**Who and how often.** Whoever may send a spawn form: signed in, not banned or muted, email
confirmed if it must be ([0060](0060-confirmed-emails-and-account-recovery.md)), a redeemed tester code, a genial left, spawning not paused. So nobody
who couldn't use the answer can spend money. 5 notes an account in 24 hours, counted in
`platform.vision_uses` (who and when, nothing else; swept after a day) before the call, whatever
comes back. Over everyone, `GENAI_VISION_DAILY_CALLS` (50) a day, and every call counts in the
agents' global daily budget (`GENAI_DAILY_BUDGET_EUR`), not in the spawn pool: there is no spawn yet.

**Price.** Anthropic's is in `prices.toml`. fal gives no rate for Whisper's A100 compute seconds. The
first real note (20 s, 2026-12-19) showed USD 0.00 in the fal dashboard, under half a cent once
rounded, and cost USD 0.0002 of Claude. From 2026-12-20 `prices.toml` counts USD 0.003 a note for
Whisper, the owner's figure (0.01 before). That note took 10.6 s: Whisper 7.3 s, Haiku 3.2 s. The
moderation server logs the split for every note.

**Off until turned on.** `API_VISION_BACKEND=off` (the default) answers `503 vision_unavailable`.
On needs the moderation service, `FAL_KEY` and `ANTHROPIC_API_KEY`.

## Consequences

- A voice note is personal data sent to two processors (fal, then Anthropic as text). The privacy
  policy must say so ([0061](0061-admin-dashboard.md)'s table).
- The moderation service is now "the paid calls the API may ask for"; its name is kept.
- A note that fails after it was counted still costs one of the 5.
- `.m4a` is what the app records and what fal lists. `.aac` is accepted and checked, but fal's API
  page doesn't list it and it has not been tried against fal.
