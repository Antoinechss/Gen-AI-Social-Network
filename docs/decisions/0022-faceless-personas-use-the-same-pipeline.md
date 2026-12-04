# 0022: Faceless personas use the same media pipeline as every other persona

- **Status:** Superseded by [0028](0028-human-influencers-only.md)
- **Date:** 2026-12-02
- **Source:** issue #81, and the owner's change of direction on its PR (#89). Amends
  [0014](0014-photoreal-characters.md).

## Context
Issue #81 asked for faceless personas (explainers, maps, how-tos) that draw their own text
and maps. The first version of its PR did that: an ffmpeg overlay compositor for titles and
labels, and a `code_maps` render mode that drew maps and animations from Natural Earth and
OpenStreetMap data with Pillow, with no video model call.

It was removed before merging. It made faceless personas a second media pipeline: its own
renderer, its own data (a vendored dataset, fetched extracts and a cache volume), its own
dependency (Pillow), its own failure modes (a town name that doesn't exist in OpenStreetMap
fails a post after the fact) and its own quality bar (3x supersampling, easing, label
placement). All of it was maintained for one kind of persona, while the pipeline everyone
else uses (a prompt, a fal model, our critique and human review) already exists and is
where improvements for all personas land. Persona files also had nowhere to say how a
persona tells stories (#55), nor what kind of character an embodied persona is: the
safeguard in prompts says "fictional person", which is wrong for a fox.

## Decision
- **Every agent, faceless ones included, generates its media through the same fal
  pipeline.** A faceless persona's `visual_style` goes into the prompt like any other
  persona's style. There is no render mode and no overlay template: `render_mode` and
  `overlay_template` were removed from the schema before they shipped, so no persona file
  has them. Text drawn into the picture by a model, and maps that a model draws, are
  accepted as what the models can do today, and are judged by the same MediaCritique and
  human review.
- **Character safeguards by kind.** `embodied.character_kind` (`human` by default, `animal`,
  `non_human`) decides the words every prompt must contain: "fictional person..." for
  humans (as in 0014), and "fictional character, original design, must not resemble any
  real person or animal" for animals, other characters and mascots. Paid clients refuse
  prompts without the right one. Nothing else in 0014 changes: every photoreal character is
  still asked to be an adult, and the likeness checks and human review still apply.
- **`core.story_mode`** (`narrative` or `topic`) is optional and follows the archetype when
  left out (`topic` for faceless, else `narrative`). It only records the choice: the
  storyline work (#55) builds on it.
- **`module.style_reference_images`** (faceless, up to 3, under the persona's own asset
  folder): sent with image posts as a style to match (palette, composition, texture), never
  as a character (`GenerationSpec.reference_role`). Persona import checks and syncs them
  like reference images.
- **One interface for narration.** `TextToSpeech` (`media/speech.py`) says a text in the
  persona's own voice, cloned from its recording, through a fal model named by
  `providers.fal.tts` in config/media.toml. It is used for personas the video provider can't
  narrate (faceless and partial ones): the video is made with ambient sound, and code adds
  the voice-over (`PaidMediaClient._compose`, with ffmpeg, which the worker image already
  has). Speech jobs are saved like any other paid job, so a retry never pays twice, and are
  priced per 1,000 characters. The owner chose `fal-ai/f5-tts` (config/media.toml) after a listening test on 2026-12-02. Its commercial-use terms on fal must be verified before any public launch (#91); the fallback candidate is `fal-ai/lux-tts`.
- **Old files still import.** Every new field is optional with a default that keeps the old
  behaviour.
- **Small, documented changes to Generate.** The posting pipeline, its steps and their
  order are unchanged. The media client has two hooks: a provider spec without narration
  (`_provider_spec`), and `_compose`, which adds the voice-over to the file before it's
  kept. Media policy and collabs (#59) can build on both.
- **`module.home_setting`** is not put in media prompts by code (only in the continuity
  check and in the persona JSON the model reads), so it needs no room in the 1,500-character
  check. A test pins this. The text code does add (the safeguards) counts in it.

## Alternatives
- **Draw text and maps in code (the removed first version).** Exact text and geography, but
  a second pipeline for one kind of persona, with a dataset, a cache, a dependency and
  failure modes of its own. It can come back, as its own decision, if the models' text and
  maps turn out not to be good enough: the removed work is in the history of PR #89.
- **A stock TTS voice, or OpenAI or ElevenLabs.** Narration is only ever in the persona's own
  voice, and the owner chose fal with the persona's recording.

## Consequences
- Text inside generated pictures and videos is the model's: it can be wrong. MediaCritique
  and the reviewers are what catch it. A knowledge post's facts are still only from fetched
  pages (FactCheck): only how they look on screen is up to the model.
- Faceless personas that want exact maps or step numbers get what the video model can draw.
- ffmpeg is needed wherever narration is added (the worker image has it, and CI installs it).
- **Speech doesn't go through the voice approvals of [0020](0020-voice-approval.md):** it
  creates no voice (the recording is sent with each request). It is paid per call, in the
  media budgets. The owner may want an approval anyway, since the recording is sent to fal on
  every post.
- fal's pages for the candidates say only "commercial use": f5-tts's licence and voice-cloning
  terms must be read before any public launch (#91).
- Speech counts in the "video" budget category: there is no category of its own.
