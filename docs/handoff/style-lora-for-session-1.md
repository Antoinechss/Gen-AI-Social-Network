# The house-style LoRA is trained: what session 1 needs for the StyleStep

Written 2026-12-13 by the session that ran the style-LoRA pipeline (`scripts/style/`, issue #326).
For the session that owns the spawn pipeline (`services/agents/src/genai_social/spawn/`). Nothing under
`services/` was touched. Results and costs: [the plan](../plans/style-lora.md#test-results).

## Decided by the owner (2026-12-13)

1. **`[style.lora]` gets its own `template` and `negative`**: the two locked blocks below, verbatim. `house`
   keeps its own, so each can roll back alone. `LoraStyle` stops borrowing the house template and negative.
2. **The weights URL comes from an environment variable and is never in the repo** (not in `spawn.toml`, not
   in a test, not in an ADR). `weights_url` stays empty in the file and the variable fills it; the name is
   yours (suggested: `GENAI_STYLE_LORA_URL`, like the other `GENAI_` settings; add the name, never the value, to
   `alpha.env.example`). The owner gives the value; it is `lora_url` in `lora.json` beside the local copy. **The
   local copy of the weights is kept**, so if fal's URL dies the file is uploaded again and only the variable
   changes.
3. **`LoraStyle.video_line()` drops the trigger word**: it returns the house line unchanged (the LoRA only
   works on the FLUX endpoints, not on Kling).
4. **Where the safeguard goes is session 1's call** (`pipeline._image_prompt` appends it after the prompt; the
   test had it inside the character clause).
5. **The training zip**: the owner asks fal support to delete it. Nothing to do in code.

## The LoRA

| | |
|---|---|
| Trained | 2026-12-13, 08:47 to 08:55 (+01:00), `blackforestlabs/flux-3/klein/base/trainer`, 1,000 steps, 40 images with the owner's approved captions (USD 4.30) |
| Trigger word | `gnl-style` (the first words of the prompt) |
| Scale | **1.0** (the owner's pick; at 1.2 the same seed gave another build and clothes, so a higher scale moves the picture, not only the style) |
| File | `lora.safetensors`, 160,696,200 bytes, sha256 `dbeb5cbfcb7f312496d56342099871bf8039a00b9b74421de1122a9fbfdd39b1` |
| Where it is | The local copy: `.style-runs/20261213-084713-lora/lora.safetensors` in the style worktree (`../genial-style`; git-ignored). fal's URL for it: `lora_url` in `lora.json` next to it, **not written here: the repo is public** and fal's CDN is public by default (anyone with the URL can download). |

The URL goes in through an environment variable (decision 2 above): `spawn.toml` is committed to a public repo, so
a URL in it would be published, and fal's CDN is public by default. **fal states no default retention for CDN
files**, so our copy is kept: if the URL dies, upload it again and change the variable's value.

## The prompt that was tested (variant A)

Placeholders are the same as `[style.house]`'s: `[accent]`, `[character]`, `[action]`, `[setting]`, `[shot_size]`.
The tested prompt is `gnl-style, ` + this template filled in (the brief's template as written, plus the volume
words as the last clause):

```
Stylized 3D animated film still, hand-painted texture, visible brush and print grain in the shading, subtle ink linework on edges, graphic directional lighting with crisp shadows, muted palette with [accent] accents, grounded slightly stylized proportions, normal-sized eyes, [character], [action], [setting], candid off-centre framing, [shot_size], three-dimensional rounded forms, real depth and volume, soft directional light with cast shadows, rim light, painted textures on 3D shapes.
```

Negative prompt (fal's own `negative_prompt` field, not "Avoid:" in the prompt):

```
glossy, plastic skin, airbrushed, big round eyes, chibi, cute, baby face, toothy grin, bokeh, golden hour glow, oversaturated, centred portrait, symmetrical face, photorealistic, text, logo, watermark, shop signs, lettering
```

For a character, `, fictional person, must not resemble any real, identifiable person` follows the character
description inside the prompt (ADR 0014); a scene says `no people in the frame` instead.

## Models and request

| Use | Model id (already in `media.toml`: `image_lora`, `image_lora_with_references`) | Price |
|---|---|---|
| New image | `blackforestlabs/flux-3/klein/base/text-to-image/lora` | USD 0.035 at up to 1 MP |
| Image from references | `blackforestlabs/flux-3/klein/base/edit-image/lora` | USD 0.035 plus input megapixels (not in `prices.toml`) |

The body that was tested (`scripts/style/compare.py` `build_request`): `prompt`, `negative_prompt`,
`image_size` (1024x1024), `num_images: 1`, `seed`, `output_format: "png"`, `enable_safety_checker: true`,
`enable_prompt_expansion: false`, `loras: [{"path": <weights_url>, "scale": 1.0}]`. `FalMediaClient._lora_image`
builds the same, with `image_size` as `{width, height}` and no seed.

## For `[style.lora]` and `LoraStyle`

As the code is on main, `LoraStyle.image()` is **not** what was tested:

1. **Another template and negative (decided: its own).** It sends `gnl-style, ` plus the *house* template
   ("Painted illustration with real volume, 2.5D, ...") and the house negative ("smooth 3D render, CGI animated
   film look, ..."). The LoRA was trained on the owner's images and tested with the template above; the house 2.5D
   wording on the LoRA is untested. Give `[style.lora]` its own `template` and `negative` (the two blocks above)
   and have `LoraStyle.image()` use them.
2. **Where the safeguard goes (your call).** `pipeline._image_prompt` adds ` (fictional person, ...)` at the end of the prompt,
   after the volume words; the test had it inside the character clause. The same words, another place: untested,
   probably harmless.
3. **`LoraStyle.video_line()` (decided: drop the trigger).** It puts the trigger in front of the Kling video line.
   The LoRA only works on the FLUX endpoints, so for Kling `gnl-style` is noise: return the house line.
4. **References are untested.** `edit-image/lora` (up to 10 references, "the first image" wording) was not run, so
   the reference set and the angles of a look have no verified result yet. Its price entry also lacks the input
   megapixels (the plan's risks).

## What was tested, and what wasn't

4 prompts only: a close-up, a man in the night rain, two adults talking and a colourful market. The volume words
(variant A) were tested on 2 of them, the close-up and the market. Not run: the fixed 10, set 2 in full, the base
column, anything with references, any spawn look. So the owner should still approve a live check of a look set (the
plan's step 3: 3 images, about USD 0.11) before `[style] kind = "lora"`.

No paid calls were made for this note.
