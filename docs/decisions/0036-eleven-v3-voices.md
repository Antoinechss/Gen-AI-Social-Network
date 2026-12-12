# 0036: eleven-v3 makes the voices of every genial

- **Status:** Accepted (the owner's decision of 2026-12-13, after the voice bake-off's round 1)
- **Date:** 2026-12-13
- **Source:** the owner's queue: voice decision after the bake-off (issue #266)

## Context

The bake-off (ADR 0034, `uv run bakeoff`) made the same two lines with three voice design
models for three characters (USD 3.12 in all, USD 3 of it MiniMax for one voice). The owner
listened blind: eleven-v3 for Lucas and Livia, and for Marcus a tie with Qwen, whose sample
was not kept.

## Decision

- **eleven-v3 for every genial**, house and spawned
  (`fal-ai/elevenlabs/text-to-voice/design/eleven-v3`). **Qwen is the fallback only**, tried
  only when the eleven-v3 call fails (`fal-ai/qwen-3-tts/voice-design/1.7b`). **MiniMax is dropped**: its
  USD 3 a voice is out of proportion, and nothing in the code calls it any more. Both ids
  are in `config/media.toml` (`voice_design`, `voice_design_fallback`), their prices in
  `config/prices.toml`.
- **The spawn flow** (`uv run spawn voices`, then `pick-voice N`): eleven-v3 makes the
  samples from the form's one-line voice description in one call (it answers with a list
  of previews, three in fal's example, not promised by its schema: we keep up to
  `[voice] samples` of them, and what it gives). Every sample says the same lines, which are in
  `config/spawn.toml` (100 to 1000 characters, priced per character: about USD 0.02 a
  call). **The person who spawns listens and picks one.** The pick becomes the persona's
  own voice clip, like `spawn voice`. A line under 20 characters is replaced by the
  persona file's longer voice description (the model's minimum).
- **Fallback and cost.** The estimate a paid `spawn voices` prints lists the eleven-v3 call and, on a line
  of its own, the Qwen call that only happens if it fails; the cap counts both. A job that
  may have been sent (fal didn't answer) is never sent again, and Qwen isn't tried instead
  of it on a re-run (`voice_design.json`, the same rules as `media/fal.py`).
- **Approval is unchanged (ADR 0020).** Picking a sample creates no provider voice. Creating Kling's voice from
  the clip (`create-voice`, one paid job) is still allowed only by `spawn approve-voice`
  typed by the owner. For house genials the owner picks and approves. The owner's wording
  "the spawner picks one" is read as the sample's pick only; whether a person who spawns
  may also approve the creation of the provider's voice is a separate decision, not made here.
- **Kept from round 1:** Lucas A and Livia A (eleven-v3). Marcus's eleven-v3 sample was
  `marcus_B.mp3` of the bake-off page (the key: A was Qwen). These are in
  `services/agents/.bakeoff/` (git-ignored) and are what `spawn voice CLIP` takes for the house genials.

## Amendments (the owner's answers of 2026-12-13)

- **A top-up call.** If eleven-v3 returns fewer than 3 samples, the step makes ONE more call of
  the same model on its own, so that the spawner sees 3 whenever it can be done (the same for
  Qwen, which gives one sample a call: with its top-up, two). It is within `--max-usd`: it is
  one more call through the spend gate, listed in the estimate as "only if fewer than 3 samples
  come back" (the printed total is the worst case, every "only if" included). What was paid for is
  always kept: a top-up that fails, may have been sent (never sent again) or is refused by the cap
  leaves the samples there are.
- **Age and gender.** The form has two more fields: `age` (a number, 18 to 99) and `gender` (woman,
  man, non-binary, or the person's own words, at most 30 characters, one line; the judge reads
  both). They are required for a new form; the model keeps them optional only so that earlier runs
  decode. Both go into the voice design prompt ("A 24-year-old woman. <the voice line>") and into
  the look: the persona file's `character_description` always starts with them, so the looks, the
  angles and the intro all say them next to the look paragraph. The persona-writing prompt no longer
  says "25 or older": the character is as old as the person says (18 or older), still an adult.
  The public spawn request (contract 0.15.0) carries them: `form_from_request` (`spawn/form.py`) maps
  `CreateSpawnRequest` to the form (`home_city` to the city, `confirmed_original` to the confirmation) and
  refuses a field it doesn't know, so a field the request gains is mapped on purpose.
- **Approval, later.** The owner decided that for spawned genials the spawner's pick will count as the
  approval, for designed voices only and never for uploaded audio. House genials stay
  `approve-voice`, typed by the owner. This is **not in force**: the ADR that changes ADR 0020 is written
  when `POST /spawn/genials` is wired. Until then `spawn approve-voice` is the only approval.

## Consequences

- No paid call was made to write this: the first real one is a `spawn voices --max-usd`, after
  the owner's go on its printed estimate.
- The bake-off tool stays as it is (it records round 1); MiniMax stays in it only as history.
