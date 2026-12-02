# 0021: Text and maps are drawn by code, not by video models

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** issue #81. Amends [0014](0014-photoreal-characters.md).

## Context
Video and image models draw text badly: letters are wrong, words are invented, and a
numbered step can show the wrong number. They also can't be trusted with geography.
Faceless personas (explainers, maps, how-tos) depend on exactly that. Persona files also
had nowhere to say how a persona tells stories (#55), nor what kind of character an
embodied persona is: the safeguard in its prompts says "fictional person", which is wrong
for a fox.

## Decision
- **Overlays.** A faceless persona's `module.overlay_template` says where and how titles,
  labels, step numbers, the source line and signature elements look. The post's `overlay`
  says what they say. ffmpeg draws them onto the provider's file (`media/overlay.py`) before
  we keep it, so the critique and the reviewers see the finished media. The words go in
  files, never on a command line. Faceless prompts always say there is no text
  (`NO_TEXT`), and the model is never asked for any. The source line is set by code from the
  pages the post was written from: a model can't invent a source.
- **Maps in code.** `module.render_mode: "code_maps"` draws maps and animations with no video
  model (`media/maps.py`): Natural Earth countries (110m in the repository for world views;
  10m cut to the area and cached when the camera comes close) and OpenStreetMap town borders
  (through Nominatim, cached for good), a camera, highlights, markers and routes, and a
  country sliding over another to show its true size. Every frame is drawn at 3x and
  averaged down, at 30 fps in 1080x1920, and every camera move, crossfade and pulse eases in and out (labels simply appear).
  The model only chooses *what* is shown, from names that exist in the data (a wrong name
  goes back to it with close matches). Only `fetch`es to two fixed hosts are made, over
  https, with a size limit, and OpenStreetMap's credit is always on screen. Labels are
  placed by the renderer and drawn by the overlay.
- **One interface for narration.** `TextToSpeech` (`media/speech.py`) says a text in the
  persona's own voice, cloned from its recording, through a fal model named by
  `providers.fal.tts` in config/media.toml. It is used for maps, and for any persona the
  provider can't narrate (faceless and partial ones): the video is made with ambient sound,
  and code adds the voice-over (`PaidMediaClient._compose`). Speech jobs are saved like any
  other paid job, so a retry never pays twice, and are priced per 1,000 characters. **No
  model is chosen yet:** the owner picks one after a listening test, and until then nobody
  is narrated this way. Offline, the fake is silence.
- **Character safeguards by kind.** `embodied.character_kind` (`human` by default, `animal`,
  `non_human`) decides the words every prompt must contain: "fictional person..." for
  humans (as in 0014), and "fictional character, original design, must not resemble any
  real person or animal" for animals, other characters and mascots. Paid clients refuse
  prompts without the right one. Nothing else in 0014 changes: every photoreal character is still
  asked to be an adult, and the likeness checks and human review still apply.
- **`core.story_mode`** (`narrative` or `topic`) is optional and follows the archetype when
  left out (`topic` for faceless, else `narrative`). It only records the choice: the storyline
  work (#55) builds on it.
- **Old files still import.** Every new field is optional with a default that keeps the
  old behaviour.
- **Small, documented changes to Generate.** The posting pipeline, its steps and their
  order are unchanged. The media client has two hooks: a provider spec without narration
  (`_provider_spec`), and `_compose`, which draws the overlay and adds the voice-over to the
  file before it's kept. `CodeMapsMedia` stands in front of the client for map personas.
  Media policy and collabs (#59) can build on both.
- **`module.home_setting`** is not put in media prompts by code (only in the continuity
  check and in the persona JSON the model reads), so it needs no room in the 1,500-character
  check. The text this adds (the safeguards, "no text") does count in it.

## Alternatives
- **Ask the video model for the text.** It gets letters wrong, and invents words.
- **Map tiles or a map service.** Usage rules, keys and network dependence on every post;
  and no true-size comparison. Natural Earth is public domain and offline for world views.
- **A map library (matplotlib, cartopy, geopandas).** Heavy native dependencies. Pillow draws
  what we need, and ffmpeg (already required) encodes.
- **SVG rasterised by ffmpeg.** Not built into every ffmpeg (Homebrew's lacks it), so it
  couldn't be tested the same everywhere.
- **Vendoring the 10m data** (13 MB) **or OpenStreetMap extracts.** Too big for Git. Extracts
  are cut and cached when needed.
- **A stock TTS voice, or OpenAI or ElevenLabs.** Narration is only ever in the persona's own
  voice, and the owner chose fal with the persona's recording.

## Consequences
- ffmpeg with drawtext and libx264 is needed wherever overlays or maps are made (the worker
  image has it, and CI installs it). The fonts are DejaVu, which come with it.
- Pillow is a new dependency (approved by the owner).
- A worker needs network access to GitHub (10m data) and Nominatim (town borders) the first
  time an area is drawn. Nominatim's policy allows one request a second and no bulk use, and
  asks for an identifying User-Agent: set `GENAI_MAPS_USER_AGENT` with a contact if many town
  maps are made.
- A model-written town name may not exist in OpenStreetMap: that post fails, with the name in
  the error. It is only found out when the media is drawn.
- A map has no sound unless narrated, and a narrated video's own ambient sound is replaced by
  the voice-over.
- **Speech doesn't go through the voice approvals of [0020](0020-voice-approval.md):** it creates
  no voice (the recording is sent with each request). It is paid per call, in the media
  budgets. The owner may want an approval anyway, since the recording is sent to fal on every
  post.
- fal's pages for the candidates say only "commercial use" (and `fal-ai/lux-tts` can't be
  read): their licences and voice-cloning terms must be read before choosing.
- Speech counts in the "video" budget category: there is no category of its own.
