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

## Amendment (2026-12-13, after the first paid run): route A is locked, route B is rejected

The intro's voice sounded more AI-like than the eleven-v3 sample, so the owner had one alternative tried on
the same intro video (no new Kling video):

- **Route A (kept):** Kling speaks the lines with `create-voice` from the picked designed sample
  (ADR 0020, 0039). Nothing changes in the pipeline.
- **Route B (rejected after listening):** eleven-v3 speaks the three lines with the designed voice saved
  permanently from sample 3 (`fal-ai/elevenlabs/text-to-voice/create`, then `fal-ai/elevenlabs/tts/eleven-v3`),
  and `veed/lipsync` puts them on the existing video. It worked technically (the picture is unchanged and the
  mouth follows the audio) but the owner did not prefer it. Its costs, from the price book (fal gives no price
  for these calls): create-voice at most USD 0.05 (no published price), three lines of 194 characters about
  USD 0.019, 16 s of lip-sync USD 0.107: about USD 0.13 per intro. It also replaced Kling's audio track and
  could not keep each line inside its 4 s shot (the lines run 3.6 to 5.3 s).
- **Route B is not in the production path and never was in code**: it ran as a one-off script outside the
  repository. Nothing in `config/media.toml` or the code calls an ElevenLabs TTS, `text-to-voice/create` or a
  lip-sync model. Their prices stay in `config/prices.toml`, marked unused, so that a later test can be priced.
  The ids stay in the fal key's model list, unused: `fal-ai/elevenlabs/tts/eleven-v3`,
  `fal-ai/elevenlabs/text-to-voice/create`, `veed/lipsync`, `fal-ai/sync-lipsync/v2/pro` (fallback, not
  automatic: USD 0.0834 a second).
- **One thing is left in the provider's workspace:** the voice "Livia (livia_lost_again)", saved by the test
  (id `RBGO3xMpmmKkzV6q71qq`). It cannot be deleted from here and nothing uses it.

## Amendment (2026-12-15, after the first real spawn): an accent in every prompt, a line written for the character, new voices

The three samples of the first real spawn (Elias) all had an Indian accent: the form's voice line named
none, and eleven-v3 picks one when the prompt has none.

- **An accent is always stated.** The voice prompt ends with "Speaks with a American English accent." unless
  the person's own voice line names one (the word "accent", or a nationality or region from
  `[voice] accent_words` in `config/spawn.toml`). The default is `[voice] default_accent`. Only the person's
  own line decides: the persona file's description (written by the model) does not.
- **A quick delivery is always stated too** (second amendment, same day). eleven-v3 exaggerates the
  adjectives of a voice line: Elias's "Low, calm, slightly amused, unhurried" gave voices that were far too
  slow, low and sleepy. The prompt now also says `[voice] default_pace`: "Speaks quickly and energetically,
  like a creator talking straight to camera on social media, natural and clearly articulated, never sleepy
  or monotone." The line's own adjectives (low, calm, warm) stay tone and timbre, not pace. Only an explicit
  request for a slow voice in the person's own line drops it (`[voice] slow_words`: slow, sleepy, whisper,
  hushed, tired, lazy, drawl, monotone...; "calm", "low" and "unhurried" are not on the list).
- **The same delivery is sent to Kling** for every speaking shot of the intro and of the posts
  (`[video] delivery` in `config/media.toml`, a shorter wording than the voice prompt's, to leave room
  for the place): a line of its own, `Delivery: speaks quickly and energetically, like a creator talking to camera,
  never sleepy or monotone.`, after `@Element1 says: "..."`, which keeps its form. It is left out of a shot where
  it would not fit the 512 characters (the words and the action come first), and from a shot nobody speaks
  in. It does not look at the persona's `speaking_pace`.
- **The sample says a line written for the character**, not one text for everybody. The cheap model
  (`SpawnVoiceLine`, about USD 0.001, on the spawn's own cap) writes two or three short spoken sentences from
  the persona's personality, traits and tone and the start of its story (`spawn/voice_line.py`), 110 to 320
  characters, with no real person, brand, address or markup (the schema checks the last two). It is written
  once and kept in the run (`voice_text`): every sample, and every new set, says the same line, so they can be
  compared. If no valid line comes back, the neutral `[voice] text` is used: a model failure never stops the
  voices. The estimate prices the longest line (320 characters: USD 0.032 a call).
- **New voices.** `POST /spawn/genials/{id}/voices` (contract 0.21.0) replaces the three samples with a new set
  while the spawn is `looks_ready`, twice at most (`new_voices_left`, from 2): the `voices` phase makes one
  more call of the same model for the same line, under a job key made from the phase's own number (a phase
  run again by Temporal continues the call; it never pays twice). The looks and their tries are not touched.
  It costs what a voice call costs, on the spawn's cap (USD 4, plus the remake's allowance). If the call
  fails, the spawn goes back to the pick with the voices it had (the try is spent), and is neither failed nor
  refunded. For a spawn that waits and has no app button yet, `python -m genai_social.spawn.redo_voices <id>`
  prints the estimate, and `--go` queues the same phase (docs/runbooks/spawn-go-live.md).

## Amendment (2026-12-15, third): what a genial says is ONE monologue, written whole, checked, then split

The first real intro's lines were disconnected infinitive fragments with no meaning and no link between them: the
plan model wrote each shot's words separately, in one answer with the shots. Now (`agents/script.py`,
`spawn/script.py`, `spawn/intro.py`):

- **The script comes first.** A better model (`frontier`, step `SpawnIntroScript`, about a cent or two) writes ONE
  short first-person monologue in natural everyday English: a hook, the reason, a punchline; 2 to 4 complete
  sentences, each linked to the one before, within the spoken-word budget (24 words, at 2.7 a second). The plan's model
  then only says what each shot shows and which shots speak (`IntroPlanDraft`); **code** spreads the script's whole
  sentences over the speaking shots in proportion to their length (`script.spread`), so the model cannot break the
  words into fragments again. The script is kept in the run (`intro_script`): a step run again does not pay twice.
- **A cheap check before any video is paid for** (`script_problems`, no model): every sentence 3 to 25 words, a capital
  letter and an end mark, no infinitive or -ing fragment, a subject or a verb, and (for the intro) 2 or more sentences
  that follow from each other ('so', 'but', 'because', 'that's why', or an 'it'/'that' pointing back). A refused
  script goes back to the model with the reasons (a cent), never to Kling. The check is a heuristic: it can refuse a
  fine sentence, which only costs a retry.
- **Posts** write their narration the same way: one monologue, told so in the draft's prompt, by the `frontier` model
  for a spoken video (it was `mid`: the words are what a video is judged on; a few cents more a video), checked for
  fragments in `PostDraft` (the link between sentences is not required of a post: its narration may be facts), and
  split between the shots by code as before.

## Amendment (2026-12-16, fourth): each preview's voice id is kept

fal's answer for eleven-v3 design lists, for each preview, a `generated_voice_id`, and has an optional top-level
`voice_id` ("the ID of the saved voice"). Until now only the audio was kept, so a designed voice could never be used
again (for speech-to-speech, for instance): the audio of a preview is not a voice. Now each sample keeps its
`generated_voice_id` (`VoiceOption.preview_id`) and the answer's `voice_id` (`saved_voice_id`, the same on every sample of
one call) in the run's state. They are never sent to the API or the app, and they cost nothing.

Not known (fal's page doesn't say, so nothing relies on it): how long a preview id lasts, whether fal saves a preview
into `voice_id`, which one, and whether `fal-ai/elevenlabs/voice-changer`'s `voice` field takes an id at all (it says
only "the voice to use", default `Rachel`). Only a paid test can tell; it is not part of this change.

## Amendment (2026-12-16, fifth): the script's attempts are kept, the limit is a hard number, the link is a warning

The first real script run (Livia as a stand-in, 3 paid calls) was refused three times by our own checks (36 words, 26
words, "not linked") and left nothing to read: the retries were inside the validator, so the texts were lost.

- **Every attempt is kept** in the run (`intro_script_attempts`: the model's raw text, its word count and each check's
  verdict, passed ones too) and logged. `spawn.redo_intro` prints them.
- **The attempts are ours, not the validator's** (`spawn/script.py`): up to `script_attempts` = 3 calls, each refused
  one goes back with its reasons. If all are refused the intro **stops before the plan and the video are paid for**
  (`ScriptRejected`, a `StepFailed`: the genial stays hidden, `intro_status` pending, nothing queued, never retried by
  Temporal), and the owner resumes it with `spawn.redo_intro <id> --go` (a new script, then the video).
- **The prompt says the limit as a hard number** (24 words) **and asks for 4 fewer** (20), with one 16-word example of the
  shape. The 24 comes from 15 s x 60% x 2.7 words a second; the shots that speak can hold 12 s, so `word_tolerance` = 2
  words more are accepted (26 words: 9.6 s, 64%, which the music mix treats as a dense voice).
- **The link between sentences is a warning**, not a blocker: a word list can't see a link. Ten hand-written scripts (5
  good, 5 bad): the link rule rejected none of the good ones, but the "no verb" rule rejected 2 (irregular past verbs,
  a two-word punchline), so that rule now applies only to short sentences and not to the last one. The other rules
  (infinitive and -ing fragments, one-word sentences, clauses without a main sentence) still refuse every bad one.

## Amendment (2026-12-16, sixth): the intro is the genial presenting themselves, in 3 candidates

The intro's script was a story about the character's life. It is now the genial **presenting themselves to the
camera**: (1) their first name, (2) their situation right now (from the start of their story), (3) what they want,
(4) one honest feeling or contradiction that makes people want to follow them; a joke is optional. Casual, like
talking to a friend. The prompt shows one example for tone and shape, never to be copied ("Hey, I'm Elias. Just
moved to NYC, trying to find a life outside the office. I love the vibe, but I'm kind of lonely."), asks the 3
candidates to start differently (at most one with "Hey, I'm") and keeps the hard limit of 24 words (aim 20).

- **One call returns 3 candidates; the first that passes is used.** The model is asked again (with every refused
  text and its reasons) only if all 3 fail, up to `script_attempts` = 3 calls. All candidates are kept with their
  verdicts (`ScriptAttempt.call` says which call wrote it). Nine refused candidates stop the intro as before.
- **New checks:** the character's **first name must be in the script** (blocking), and **a chain of scraps** (more than
  one sentence of three words or fewer with no subject and no verb: "New city. No friends. Big office.") is refused.
  Natural speech is accepted: a dropped "I" ("Just moved to NYC") and contractions as subjects ("I'm", "that's").
  The reference example is a test: it passes every check.
- **The plan is not a talking head:** the character does everyday things from their life while they talk (walking
  down their street, ordering at a cafe...). The first shot must speak, to the camera (its prompt says so), checked in
  `IntroPlanDraft`. The silent-shot and speech-share rules are unchanged.
- **For intros only.** Posts keep their own narration rules.
- **`spawn.script_preview <handle>`** (the owner's tool, on the server): prints the estimate; with `--go --max-usd` makes
  the one call, shows the 3 candidates with their verdicts, and lets the owner pick one or type their own (or
  `--text "..."`, free). The text is saved in the run as `intro_script`, and the next intro (a remake, or
  `spawn.redo_intro --go`) says exactly it: the plan chooses the shots, the words are spread over them by code. A typed
  text that a check dislikes is used as written, unless it is longer than the video can hold.

## Amendment (2026-12-16, seventh): every shot a different activity, and where the body is

Elias's remake had coffee in almost every shot and, in the last, him sitting on the floor in front of his sofa. The
one cafe in our prompts was our own: the intro plan prompt's example list ("ordering at a cafe"), which the model
copied into every shot. The prompt now has no list of activities. For intros **and post videos** (`agents/shot_rules.py`):
every shot is a different activity from the character's own story; a prop or a place appears in at most one shot unless
the story needs it again; and each shot says clearly where the body is and what it rests on ("sitting on the sofa,
feet on the floor"; the examples differ from each other and say they show the form only). An intro plan whose shot
doesn't say a pose is sent back to the model (`IntroPlanDraft`, a heuristic on pose words); a post video's prompt asks
for it when the character is in the shot, with no check, since some of its shots are details with nobody in them.

## Amendment (2026-12-17, eighth): a steady voice sample

The video model's voice is made from the sample, and Kling's own guide asks for a clean, single voice at a moderate
speed with one consistent emotion. Our line asked for "a laugh, a hesitation" in 110 to 320 characters, said quickly.
Now: **290 to 350 characters** (20 to 25 s), one steady emotion, **no laughs, hesitations or "..."** (checked on the
line, and said in the voice prompt), at a **natural, moderate pace** (`default_pace`; a voice line that asks for slow
is still honoured). A sample longer than 29.5 s is cut (the video model takes 5 to 30 s). **The videos' own speech
stays quick** (`config/media.toml` `delivery`). Not measured: no paid comparison; the owner compares the next genial's
voice with Elias's.

## Consequences

- No paid call was made to write this: the first real one is a `spawn voices --max-usd`, after
  the owner's go on its printed estimate.
- The bake-off tool stays as it is (it records round 1); MiniMax stays in it only as history.
