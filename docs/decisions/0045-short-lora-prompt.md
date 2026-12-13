# 0045: The LoRA gets a short prompt of no style words, in real places

- **Status:** Accepted (docs/plans/spawn-wiring.md, after the first paid run)
- **Date:** 2026-12-13
- **Source:** the owner's decision after the first paid Livia run and a 3-image A/B (USD 0.105); amends [0034](0034-cartoon-genials.md) and [0042](0042-cartoon-posting.md)

## Context

The first paid run drew six looks that all looked like generic animated-film faces (large eyes,
smooth skin), unlike the LoRA's training set and unlike the compare page. The LoRA was applied (fal's
response reports the weights' download; the weights' URL is the trained one). The prompt was the cause:
variant A's template opened with "Stylized 3D animated film still" and ended with volume words, which
pulled FLUX 3 Klein toward a 3D cartoon look, and the 70-word character paragraph and the plain studio
backdrop gave it nothing real to draw. The training set is flat, refined editorial illustration with
fine lines, soft flat shading, natural proportions, small eyes, calm expressions and real settings.

The A/B (same seed, same character, a Lisbon street): a short prompt with no style words at scale 1.0
matched the training set; the old template did not; scale 1.2 only made the lines heavier.

## Decision

- **The LoRA's template has no style words**: the trigger word, then only what is in the picture:
  `[character], [action], [setting], off-centre, [shot_size].` (`[style.lora]` in config/spawn.toml,
  key `lora-v2`, scale 1.0). Its negative prompt is the A/B's: `big round eyes, baby face, toothy grin,
  bokeh, golden hour glow, centred portrait, symmetrical face, text, logo, watermark, shop signs,
  lettering`. Cartoon posts (ADR 0042) use the same template, so they lose "3D animated film still" too.
- **A short character line.** The existing persona step (`SpawnExpand`, no new call) writes
  `character_description` as one line of about 30 words (at most 35, checked): age and gender, hair, one
  face detail, the outfit; the person's identity details are kept, style and mood adjectives are not.
  The safeguard phrase (ADR 0014) stays in the character's clause.
- **Real places.** The same step writes three `look_settings`, different real, everyday places in the
  persona's city, the first where its story starts (no readable signs, no brands, nobody's home). The
  run keeps them (`SpawnRun.look_settings`), each look records its own (`LookOption.setting`), and the
  `[backdrop]` section of the config goes. A run made before this uses the persona's `home_setting`.
- **Three different looks**: the same character line in three places, with three poses and framings
  (waist-up, full-length, close-up) from `[[looks]]`; calm, natural, off-centre.
- **The angles follow the picked look**: the reference set is drawn in the picked look's place, so it
  is one place.
  The first angle is a straight-on, full-length front (`front_full`), not a three-quarter: the looks'
  poses vary and the edit model keeps its reference almost unchanged, so a three-quarter came back as a
  copy of look 1 (SSIM 0.98, first paid run); a straight-on full-length front is always new and shows the
  outfit below the waist.

## Consequences

- Prompts are shorter, so a look is more the LoRA's and less the model's reading of long text. The
  price is unchanged (USD 0.035 an image, 832x1040).
- The look check still judges every picture (ADR 0040). A real street can show lettering: the negative
  names it, and the check lists `readable_text`.
- The house style (`kind = "house"`) is unchanged and still uses the accent colour and its own words.
- The compare scripts (scripts/style) keep the brief's template: they test the LoRA, not the product.
- A real city in the setting is a place name only; no real person's home is named.
