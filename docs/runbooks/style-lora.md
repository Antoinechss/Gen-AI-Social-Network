# Train the house-style LoRA

Why this model and what it costs: [the plan](../plans/style-lora.md). The brief is house style v1
(2026-12-08). Everything marked **paid** needs the owner's approval of its cost, each time, and does
nothing without `--paid`: without it every script is a dry run that prints what it would send.

Run everything from the repo root, never from inside the dataset folder. The scripts use only the standard
library. Pillow and fal-client come in as `uv run --with` extras for one run, so nothing is added to the
project: the paid commands below spell out `uv run --no-project --with pillow --with fal-client python`, and
a free one works with plain `python3`. Where Pillow isn't there, only the near-duplicate check is skipped. Where tesseract isn't
installed (`brew install tesseract`), the text check is skipped and says so.


## 0. Keys

Keys are read from the environment only, never from a `.env` file, and never printed. Set them in the
terminal you run the scripts from, without leaving them in your shell history:

```sh
read -rs FAL_KEY && export FAL_KEY                 # then paste, Enter
read -rs ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY
```

Use a fal key with a spending limit. The model ids it must allow are at the end of
[the plan](../plans/style-lora.md#model-ids-to-add-at-the-next-fal-key-rotation). These calls are not in
the cost ledger (like the live test in [media.md](media.md)): note what they cost in the PR that uses them.

## 1. The dataset (the collaborator's 30 to 40 images)

One folder, images at the top level: PNG or JPG, short side at least 1024 px (no upscaling: the trainer
reads 1024), no text or logos, no near-copies, adults only, the brief's Don'ts broken by none. Keep the
folder out of Git (the scripts keep their files in `<folder>/_style/` and `.style-runs/`, both ignored by
the zip and the second by Git).

```sh
python3 scripts/style/check_dataset.py path/to/dataset
```

Free. Errors stop everything; warnings (text found by OCR, near-duplicates, a count outside 30 to 40) are
for you to look at. OCR is a hint: it has false hits on stylised surfaces and misses quiet logos. **You
still look at every image.**

## 2. Captions (paid, about USD 0.02 for 40)

```sh
python3 scripts/style/caption.py write path/to/dataset               # dry run: count and cost
uv run --no-project --with pillow --with fal-client python scripts/style/caption.py write path/to/dataset --paid           # one Claude Haiku 5.5 call per image
python3 scripts/style/caption.py review path/to/dataset              # free: _style/review.html
```

Each image gets `<name>.txt`: `gnl-style, <one neutral sentence>` (who or what, "adult man/woman" for every
person, what happens, shot size and light, **the background named explicitly** even when plain ("plain grey
background", "street at night"), so the model doesn't learn a background as part of the style, **no style
words**: the model learns the style from the pictures). The same call checks
four Don'ts and lists them in the review page: readable text, logo or watermark, a character who could be
under 18, a real person, existing character or brand. These flags are a help, not a verdict.

**You review the captions**: open `_style/review.html`, edit any `.txt` in an editor, reload. Red cards
need a look. `write` never overwrites a caption unless `--redo`. When you've read them all, you run:

```sh
python3 scripts/style/caption.py approve path/to/dataset --by "Your name"
```

It refuses while a caption is wrong (missing trigger, style words, too short), and while an image is
flagged unless you pass `--accept-flagged` after looking. Claude never runs this command for you.

## 3. The zip (free)

```sh
python3 scripts/style/make_zip.py path/to/dataset -o .style-runs/style-dataset.zip
```

It re-runs the dataset check and checks the approval's digest: if an image or a caption changed after
`approve`, it refuses. Result: a flat zip, `gnl_001.png` next to `gnl_001.txt` and so on, the same bytes
for the same dataset, with `style-dataset.zip.manifest.json` mapping the new names to yours.

## 4. Train (paid: USD 4.30 for 1,000 steps)

```sh
python3 scripts/style/train.py .style-runs/style-dataset.zip                 # dry run: body and cost
uv run --no-project --with pillow --with fal-client python scripts/style/train.py .style-runs/style-dataset.zip --paid             # asks fal to train
```

Model `blackforestlabs/flux-3/klein/base/trainer`, USD 0.0043 a step (`--steps 100` to `10000`).
It uploads the zip to fal's CDN (public by default: anyone with the URL can download it), or use
`--zip-url` for a zip you host. The job is saved in `.style-runs/<time>-lora/ledger.json` **before** it is
sent. When it finishes, the run folder has `lora.safetensors` (our copy), `lora.json` (what `compare.py`
reads) and `result.json`.

A job that may have been sent is never sent again. If the script stops while waiting:
`python3 scripts/style/train.py --resume .style-runs/<run> --paid`. If it says a job "may have been
sent", look for it on fal's dashboard and note what it cost before doing anything else; don't edit the
ledger to make it retry.

## 5. Test on the 10 fixed prompts (paid: at most USD 0.70)

```sh
python3 scripts/style/compare.py --run .style-runs/<run>                     # dry run
uv run --no-project --with pillow --with fal-client python scripts/style/compare.py --run .style-runs/<run> --paid
uv run --no-project --with pillow --with fal-client python scripts/style/compare.py --run .style-runs/<run> --paid --columns lora,base,kling   # +USD 0.28
```

Makes 10 images with the LoRA and 10 with the same model and the same seeds **without** it (does the LoRA
add anything?), and optionally 10 with Kling image o3 (what photo posts use today). Opens as one page,
`.style-runs/<run>/compare-<time>/index.html`: a row per prompt, a column per model, the brief's Don'ts at
the top. Judge each LoRA image against them: big glossy eyes, plastic skin, a default grin, golden glow,
centred symmetrical posing, brands or text, anyone not clearly 18+. Run the same command again to carry on
after an interruption: jobs already sent are not sent twice.

`--scale 0.8` weakens the LoRA if it overpowers faces; `--scale` goes 0 to 4. The prompts are in
`scripts/style/test_prompts.json` (the first 3 are the brief's; the rest are new). Don't edit them to
improve a result: add a new set. Set 2 (a night street, two characters talking, a colourful outdoor
background) is `scripts/style/test_prompts_set2.json`: `compare.py --run ... --prompts scripts/style/test_prompts_set2.json`
makes its 3 prompts x the chosen columns (6 images, USD 0.21 for lora,base) with the same brief.

**The product no longer uses this template** ([ADR 0045](../decisions/0045-short-lora-prompt.md)): after the first paid run the owner locked a short prompt with no style words (`gnl-style, <character>, <pose>, <real place>, off-centre, <framing>`) in `config/spawn.toml`. These compare scripts keep the brief's template to test the LoRA.

Since 2026-12-13 every prompt of every set gets the **volume words** after the template ("three-dimensional
rounded forms, real depth and volume, soft directional light with cast shadows, rim light, painted textures
on 3D shapes") and a changed negative prompt ("3D render look" out, "shop signs, lettering" in): `prompt_add`,
`negative_remove` and `negative_add` at the top of `test_prompts.json`, the owner's pick (variant A, LoRA scale
1.0, [the plan](../plans/style-lora.md#test-results)). The template is as the brief wrote it. A set file can
override them with its own keys (`"prompt_add": ""` and `"negative_remove": []` for none:
`test_prompts_min.json` does, to keep the prompts of the first run).

`--columns lora@1.0,lora@1.2` makes one LoRA column per scale (only `lora` takes `@scale`), and
`--previous <an earlier compare folder>` adds its `lora` images as a first column, for free, so a change
reads next to what it changes. `test_prompts_volume.json` (2 prompts x 2 scales = 4 images, USD 0.14) is the
depth-and-volume test of 2026-12-13. A run writes its folder under `<run>/.style-runs/`.

## 6. If it passes: switch the genials

[The plan's section 3](../plans/style-lora.md#3-switching-the-genials-to-the-lora): three code items for
session 1's package, the model ids and prices in `media.toml` and `prices.toml` (owner confirms), then
`[style] kind = "lora"` in `config/spawn.toml`. Back to `"house"` undoes it.

## If something goes wrong

| Symptom | What to do |
|---|---|
| `FAL_KEY isn't set` | Export it in this terminal (step 0). The scripts never look in `.env`. |
| `make_zip` says the captions aren't approved or changed | Review, then `approve` again. |
| `train.py` can't upload | Run it with `--with fal-client`, or pass `--zip-url`. |
| A job "may have been sent" | fal's dashboard first. Never edit the ledger to retry. |
| A rejected job (HTTP 4xx) | Rejected jobs may still be billed: check the dashboard; the error shows fal's error type, never its message. |
| Every image looks the same | Too many steps for the dataset: try `--steps 500` (USD 2.15) and compare; fal's advice is to sweep 500, 1,000 and 2,000. |
