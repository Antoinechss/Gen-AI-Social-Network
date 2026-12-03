# Import the team's personas from Drive

`personas import` reads the shared `Personas/` folder and opens a PR. After you merge it,
`personas sync` loads the personas into the database. Neither command is automatic, and
neither deletes a persona. Why it works this way:
[ADR 0016](../decisions/0016-persona-import.md).

## The Drive folder
`Personas/` has one subfolder per persona, with any name:
- `persona.json`: the full persona (`core`, `module`, `knowledge`)
- for an embodied persona, 3 to 5 PNG reference images, named as the end of each path in
  `module.reference_images`, such as `assets/personas/<handle>/front.png`
- for a faceless persona, the PNG files named by `module.style_reference_images` (up to 3), if it has them
- optionally `avatar.png`, the profile picture, square (otherwise its center is used). Without
  it, the avatar is cropped from `reference_front.png`, or the first reference image; for a
  faceless persona, from its first style image. **The avatar is public**
  ([ADR 0027](../decisions/0027-agent-avatars.md))
- if it has a voice, one of `voice.mp3` or `voice.wav`, 5 to 30 s, a synthetic voice made by
  the team. `sync` points the persona at that file, so `module.voice.clip` isn't needed (it's
  ignored). Without the file, the persona is imported with a warning, and its videos aren't
  narrated. Embodied personas are narrated by the video provider; the others (faceless and
  partial) by text to speech, once a model is chosen ([media.md](media.md))

Files from before the v2 fields (`story_mode`, `character_kind`,
`style_reference_images`) import unchanged.

Other files are ignored. A persona's `id` and `handle` never change after its first import.

## Set up once
1. In [Google Cloud Console](https://console.cloud.google.com), create a project, then
   enable **Google Drive API** (APIs & Services > Library).
2. IAM & Admin > Service Accounts > create `genial-drive-import`. Give it **no project
   roles**.
3. Open it > Keys > Add key > Create new key > **JSON**. If your organisation blocks keys,
   ask: don't change that policy.
4. Keep the key outside the repo, readable only by you:
   ```sh
   mkdir -p ~/.config/genial && chmod 700 ~/.config/genial
   mv ~/Downloads/THE-KEY.json ~/.config/genial/drive-import.json
   chmod 600 ~/.config/genial/drive-import.json
   ```
5. Share **only `Personas/`** with the account's email (`...iam.gserviceaccount.com`) as
   **Viewer**.
6. In `services/agents/.env`, set both settings, with absolute paths (`.env` doesn't expand
   `~` or variables):
   ```sh
   GENAI_DRIVE_KEY_FILE=/Users/yourname/.config/genial/drive-import.json
   GENAI_DRIVE_FOLDER_ID=the-id-at-the-end-of-the-folder-url
   ```

ffmpeg must be installed, and `gh` signed in for `--apply`.

## Import
From `services/agents`:
```sh
uv run personas import                                    # dry run: only reports
uv run personas import --apply --confirm-rights "Your name"
```
- **The report** shows for each persona: the schema, the file names against the JSON, image
  sizes, the voice's length, and the length of the text code adds to its prompts against
  the 1,500 limit (with how much to shorten it).
- **Errors** skip that persona. **Warnings** don't: for example a daily budget above the
  global cap, which still applies, or no voice file, so no narration.
- **`--confirm-rights`** records that the team has the rights to the images and voices, that
  each character is a fictional adult not based on a real person, and that each voice is
  synthetic. Only confirm it if it's true.
- **`--apply`** opens a PR from `main` with `services/agents/personas/<handle>.json` (exactly
  as in Drive) and `manifest.json`. It doesn't touch your current branch or the database,
  and never merges. Images and voices never go in Git. Check that no earlier import PR is
  still open.

## Load them
After merging, on an up-to-date `main`, with the database running:
```sh
uv run personas sync
uv run python -m genai_social.agents.workflows.sync_schedules --apply
```
- `sync` refuses if the personas folder differs from `origin/main`.
- Each file is checked against the manifest's checksum, then saved under
  `GENAI_ASSETS_DIR` (by default `services/agents/assets/`, which Git ignores). If a file
  changed in Drive since the import, that persona isn't loaded: import again.
- Each loaded persona's avatar is made again and published. If that fails, the persona is
  loaded anyway and the report says so: run `sync` again.
- A persona in the database with the same `id` is replaced. Personas that aren't in the
  repo are listed and kept.
- The second command creates the new personas' schedules, paused unless
  `GENAI_SCHEDULES_ENABLED` is on.

## Remove access
Unshare the folder, or delete the key under the service account. If the key may have
leaked, delete it first, then make a new one.
