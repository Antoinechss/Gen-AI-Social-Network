# Plan: the house-style LoRA, from dataset to genials

**Status: plan, and the scripts to carry it out (scripts/style/, [runbook](../runbooks/style-lora.md)).
Nothing paid has run.** Written 2026-12-12 by session 3 from `main` at 28ae3abf. Prices and model ids
were read on fal's own pages on 2026-12-12 and are **not yet confirmed by the owner**: nothing here is
in `config/media.toml` or `config/prices.toml`. The style is the brief v1 of 2026-12-08.

## What this decides

1. Which fal trainer and which inference model to use for the style LoRA (recommendation below).
2. How the dataset becomes a trained LoRA and a test page (scripts, runbook).
3. How photo generation switches to the LoRA through session 1's `StyleStep`, and what that needs that
   isn't config (it's three small things, listed for session 1).

## 1. Trainers compared

fal pages read 2026-12-12 (no page shows a price date). "1K" = one output image up to 1024x1024.

| | **A. FLUX 3 Klein** (recommended) | B. FLUX.1 fast, `is_style` | C. FLUX.2 [dev] v2 | D. FLUX.2 [klein] 9B base |
|---|---|---|---|---|
| Trainer id | `blackforestlabs/flux-3/klein/base/trainer` | `fal-ai/flux-lora-fast-training` | `fal-ai/flux-2-trainer-v2` | `fal-ai/flux-2-klein-9b-base-trainer` |
| Training price | USD 0.0043 a step, min 100: **USD 4.30** at 1,000 steps | USD 2 a run, "scales linearly with steps" | USD 0.0064 a step: USD 6.40 | USD 0.0043 a step: USD 4.30 |
| Captions | one `.txt` per image; images without one use `trigger_phrase` | `is_style` **turns captioning off** and uses the trigger word instead | one `.txt` per image, or `default_caption` | the same |
| Trigger word | `trigger_phrase` | `trigger_word` | none (put it in the captions) | none |
| Training resolution | 512, 768 or **1024** | not settable | not listed | not listed |
| Inference, base (text) | `blackforestlabs/flux-3/klein/base/text-to-image/lora`: **USD 0.035 an image at 1K** (0.0311 at 768, 0.0428 at 1.5K, 0.0544 at 2K) | `fal-ai/flux-lora`: USD 0.035 a megapixel | `fal-ai/flux-2/lora`: USD 0.021 a megapixel, plus 50% a GB over 2 GB | `fal-ai/flux-2/klein/9b/base/lora`: USD 0.02 a megapixel |
| Inference, distilled (text) | `blackforestlabs/flux-3/klein/text-to-image/lora`: USD 0.012 at 1K | none | none | `fal-ai/flux-2/klein/9b/lora`: USD 0.015 a megapixel |
| With reference images | `.../base/edit-image/lora` (USD 0.035 at 1K, up to **10** references); distilled `.../klein/edit-image/lora` (USD 0.012) | `fal-ai/flux-kontext-lora`, USD 0.035 a megapixel, **one** reference | none read | `.../9b/base/edit/lora`, USD 0.02 a megapixel of input and output, up to 4 |
| Negative prompt | yes (base endpoints) | no | no | yes (base) |
| LoRA slots | 3 (`loras: [{path, scale}]`) | any number | 3 | 3 |

Not read: the FLUX.2 [klein] 4B trainer's page (404) and the Krea trainer's page (404).

**FLUX 3 Klein is a real, newer model**, not a misspelling: fal's own guide ([how to fine-tune
FLUX](https://fal.ai/learn/devs/how-to-fine-tune-flux-with-the-api), published 2026-10-31) calls it "FLUX 3
Image Klein", an open 5.6B image model from October 2026, different from FLUX.2 [klein], and recommends it
for new work. (One source for those facts: fal's own article.)

### Recommendation: A, FLUX 3 Klein

- Trainer `blackforestlabs/flux-3/klein/base/trainer`, **USD 4.30** for 1,000 steps (fal's default; "for a
  style, 9 to 50 images is typical").
- Inference `blackforestlabs/flux-3/klein/base/text-to-image/lora`, **USD 0.035 an image** at up to 1K.
  Photo posts on Kling image cost USD 0.028 today: **+USD 0.007 an image (+25%)**.
- References (the spawn pipeline's reference set): `blackforestlabs/flux-3/klein/base/edit-image/lora`,
  USD 0.035 at 1K (input images are billed as size too: see the risks).

Why, from what the pages say (**I did not measure quality**: that needs paid images, see "the test"):
1. It takes **per-image captions**, which is the dataset plan (30 to 40 images, one neutral caption each,
   plus the trigger word). B's `is_style` switches captions off: every image would be "gnl-style" and nothing
   else, so it can't separate the style from the content, and the brief wants varied content.
2. It supports a **negative prompt**, and the brief's negative list is long and half of its Don'ts. B and C
   don't have one, so the Don'ts would only be in the positive prompt.
3. It trains at **1024**, the size we ask for, and has an **edit endpoint with LoRA taking 10 references**,
   which the cartoon genials' reference set needs (character kept across a run). B's Kontext takes one.
4. It's the one fal recommends for new work, and the price is the same as the older FLUX.2 [klein] trainer.

Cheaper but weaker for this brief: B (USD 2, FLUX.1 generation, no captions, no negative prompt).
**Optional bake-off, if you want evidence rather than my reading of pages:** train B on the same images too
(about USD 2) and compare by hand. `compare.py` only tests A, so B's output would need its own small script.
I don't recommend it unless A's test fails.

**Licence, not checked:** fal's pages only show a "Commercial use" tag for the FLUX 3 Klein endpoints. The
licence of the model itself (Black Forest Labs) was not read. **Read it before the LoRA is used for genials
that go public.**

### What it costs (all at fal's listed prices, to be confirmed)

| Step | Paid? | At most |
|---|---|---|
| Check the dataset | free (tesseract and Pillow, local) | 0 |
| Captions: 30 to 40 vision calls, Claude Haiku 5.5 | yes (Anthropic) | USD 0.01 to 0.02 |
| Train, 1,000 steps | yes (fal) | **USD 4.30** |
| Test: 10 prompts x (LoRA + same model without) = 20 images | yes (fal) | **USD 0.70** |
| Test, also on Kling image (today's model): +10 images | yes (fal) | +USD 0.28 |
| **First pass in total** | | **about USD 5.0 (EUR 4.3 at 0.86)**, USD 5.3 with Kling |
| If the style is off: a step sweep, 500 + 1,000 + 2,000 steps | yes (fal) | USD 15.05 for the three trainings, each test +0.70 |

Each paid step is a separate approval (CLAUDE.md). The scripts are dry runs unless `--paid`.

## 2. Pipeline

`scripts/style/` (standard library; Pillow and fal-client only as `uv run --with`, so no new dependency):
`check_dataset.py` → `caption.py write / review / approve` → `make_zip.py` → `train.py` → `compare.py`.
How to run each: [runbook](../runbooks/style-lora.md). The test set is `scripts/style/test_prompts.json`:
the 10 prompts are fixed, 3 from the brief and 7 new.

Safeguards the scripts keep: keys only from the environment (never `.env`), never printed; a dry run
unless `--paid`; each paid job saved before it is sent and never sent twice if it may have been sent;
files downloaded only from fal's CDN and never with our key; **captions are approved by the owner**
(`caption.py approve`, never run by Claude) and the zip refuses to be made if anything changed after;
every character prompt has `FICTIONAL_PERSON` (ADR 0014).

## 3. Switching the genials to the LoRA

Today (session 1's PR #268, `feat/spawn-pipeline` at 18f51afe, not merged; nothing of it is on main yet): the style is one pluggable step,
`[style] kind` in `config/spawn.toml`. `house` is the brief as a prompt. `lora` has `[style.lora]` with
`model`, `reference_model`, `trigger`, prepends the trigger to the same prompt, and refuses to start until
they're set. **Only the spawn pipeline uses it**: the agents' posting pipeline still writes photo prompts
for the five photoreal genials, and ADR 0034 says cartoon genials aren't posted by agents yet. The five stay
on Kling, whatever happens here (a style LoRA would pull them toward the cartoon look).

So "config only" is true for the spawn pipeline **once three things exist**. They're in session 1's package,
which I didn't touch. Asking session 1 (or a small follow-up PR by whoever brings the LoRA):

1. **A place for the weights.** fal's LoRA endpoints take the LoRA's URL in the request
   (`loras: [{"path": <url>, "scale": 1.0}]`, at most 3). `LoraStyleConfig` has no such field. Add
   `weights_url: str = ""` and `scale: float = 1.0`, make `LoraStyle` refuse without `weights_url`, and let
   `StyledPrompt` carry them.
2. **A request builder for these endpoints.** `media/fal.py`'s `_image` builds Kling's body (`aspect_ratio`,
   `resolution`, `result_type`, `@Image1` references, "Avoid: ..." in the prompt). The FLUX 3 Klein
   endpoints want `image_size`, a native `negative_prompt`, `loras`, `enable_prompt_expansion: false` (fal
   rewrites prompts by default, which would drop the trigger word and the brief's words), `seed`, and for
   references `image_urls` (up to 10) named in the prompt as "the first image", not `@Image1`. Pick the builder
   from the model id's family. About 40 lines and fake-based tests. `scripts/style/compare.py`
   `build_request` is a working example of the body.
3. **Sizes.** Keep outputs at or under 1 megapixel, which is the USD 0.035 tier: 1:1 = `square_hd`
   (1024x1024); 4:5 = 832x1040 (0.87 MP); 9:16 = 576x1024; 16:9 = 1024x576 (sizes are multiples of 16, up to
   16.7 MP). Larger sizes are other tiers (USD 0.0428 at 1.5K and up) that `prices.toml` can't express.

And two decisions for the owner, because they touch rules in `services/agents/CLAUDE.md`:

- **Where the LoRA's model ids live.** CLAUDE.md says model ids are only in `config/media.toml`, confirmed
  with their prices by the owner. Session 1's `[style.lora]` puts `model` and `reference_model` in
  `spawn.toml`. Suggested: the ids go in `media.toml` (`[providers.fal]`: `image_lora`,
  `image_lora_with_references`) with prices in `prices.toml`, and `spawn.toml` keeps only `key`, `trigger`,
  `weights_url`, `scale`.
- **An ADR** when the LoRA goes live, amending 0034 (new paid model family, LoRA weights hosted on fal's
  CDN). Not written now: it would claim a decision before the test.

### Order, and what rolls back

1. Owner approves, step by step: captions (USD 0.02), training (USD 4.30), test (USD 0.70).
2. Test page judged against the brief's Don'ts. **If it fails, nothing else changes.** Tune (more steps,
   a better dataset, `--scale`) or stay on `house`.
3. If it passes: the follow-up PR (items 1 to 3 above, the `media.toml` ids and `prices.toml` entries after
   the owner confirms them, `weights_url` and `trigger` in `spawn.toml`, tests). Its live check is one look
   set (3 images, about USD 0.11) approved on its own.
4. Flip `[style] kind = "lora"`. **Rollback is the same line back to `"house"`**: every persona records its
   `style_key`, so looks stay traceable to the style that made them.

## Test results

Run on 2026-12-13, by the owner (every paid step approved on its own). Costs are fal's listed prices
times the calls (the ledgers' estimates); the dashboard has the exact figures.

| Step | What | Cost |
|---|---|---|
| Captions | 40 images, Claude Haiku 5.5 (2026-12-12) | about USD 0.02 |
| Training | `blackforestlabs/flux-3/klein/base/trainer`, the 40 approved images and captions, 1,000 steps, trigger `gnl-style`; 08:47 to 08:55 | USD 4.30 |
| Compare 1 (09:00) | 4 prompts (m1 = p03 the fisherman close-up, m2 = a man walking in the night rain, m3 = p12 two adults talking, m4 = p13 the flower market) x Klein + LoRA at scale 1.0 and Kling image o3; the brief's template as it was | USD 0.252 |
| Compare 2 (09:25) | m1 and m4, LoRA only, same seeds (4103, 4113), the volume words added, "3D render look" out of the negatives and "shop signs, lettering" in, at scale 1.0 (A) and 1.2 (B), next to compare 1's images | USD 0.14 |

The two runs' folders are in the run's `.style-runs/` (git-ignored, local); the prompts of both are the sets
`test_prompts_min.json` and `test_prompts_volume.json`.

**The owner's verdict.** The dataset is right and the template stays ("Stylized 3D animated film still");
the first output was too flat, so the fix is in the prompt. **Variant A is locked: LoRA scale 1.0, the volume
words appended to the template, the negatives without "3D render look" and with "shop signs, lettering".** It is
now the default of `compare.py` and the test prompts (issue #326), so the fixed 10 and set 2 would be run with
it. One note from reading the images: at 1.2 (B) the fisherman's build, clothes and the hat changed a lot against
1.0 with the same seed, so a higher scale moves the picture further, not only the style; 1.0 stays closest to
the earlier run.

**What is and isn't tested.** Only m1 to m4 were made. Not run: the fixed 10, set 2 (in full) and the base
column ("does the LoRA add anything?"). m2 (one adult walking in the night rain) and m3 (two adults talking)
were made in compare 1 only, without the volume words. The exact prompt that variant A tested is the one in
the [handoff for session 1](../handoff/style-lora-for-session-1.md), which also says how it differs from what
`LoraStyle` sends today.

## Risks, open

- **Quality is measured on 4 prompts only** ([results](#test-results)): the owner locked variant A on
  them. The fixed 10, set 2 and the base column are not run.
- **The trained file's lifetime.** fal says CDN retention is "configurable" and states no default.
  `train.py` asks for no expiry and downloads a copy (`lora.safetensors`) into `.style-runs/` (git-ignored).
  If the URL ever dies, upload the copy again and change `weights_url`: config only.
- **The weights are public by default** on fal's CDN (anyone with the URL can download). They come from our
  own generated images, with no personal data, but don't paste the URL anywhere public.
- **The training zip is uploaded to fal's CDN too** (public by default, the same). Same reasoning. **fal documents
  no call that deletes one uploaded file** (checked 2026-12-13: its storage API has file ACLs, signed URLs and
  expiry settings; the only delete calls found remove a request's payloads and output files, or an asset
  collection). What the docs do give: `PUT https://api.fal.ai/v1/storage/settings` with
  `expiration_duration_seconds` makes files uploaded *after* it expire (key permission `account:settings:write`,
  the FULL preset), and Set File ACL (`assets:write`) can make a file `forbid` or `hide`, which blocks access
  but isn't a deletion. An earlier version of this plan named `POST https://rest.fal.ai/storage/files/delete`; no
  fal page confirms it, so don't rely on it.
- **Edit endpoints bill input images as megapixels too** (fal's examples). A 4-reference set costs more than
  USD 0.035: the reference-set step needs its own price entry and test before it goes live.
- **Distilled endpoints** (USD 0.012 at 1K, a third of the price) exist and fal says "base recommended"
  for LoRAs from this trainer. Untested here. If the test passes, try one distilled run for the volume
  steps (`compare.py` doesn't include it yet).
- **Dataset content is the owner's collaborator's.** The checks catch text, duplicates and size; the vision
  flags are a help, not a review. The owner still reads every caption and looks at every image.

## Model ids to add at the next fal key rotation

Required for this plan:
- `blackforestlabs/flux-3/klein/base/trainer`
- `blackforestlabs/flux-3/klein/base/text-to-image/lora`
- `blackforestlabs/flux-3/klein/base/edit-image/lora` (the reference set, when the LoRA goes into spawn)

Optional:
- `blackforestlabs/flux-3/klein/text-to-image/lora` and `blackforestlabs/flux-3/klein/edit-image/lora`
  (distilled, a third of the price, untested)
- `fal-ai/kling-image/o3/text-to-image` is already allowed (the "today" column of the test).

Also: the training zip is uploaded to fal's file storage with `fal-client`, so the key needs storage
(upload) access; deleting uploads needs `assets:write`. Give this key a spending limit, as in
[media.md](../runbooks/media.md).
