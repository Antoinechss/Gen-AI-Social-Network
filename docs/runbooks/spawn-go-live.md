# Take spawning live on the alpha

Everything between "spawning is merged" and "a person spawned a genial on the alpha", in the
order to do it. Why it is built this way: [the plan](../plans/spawn-wiring.md), ADRs
[0034](../decisions/0034-cartoon-genials.md), 0036, 0038, 0039, 0040, 0041, 0043, 0044 and 0045. How the
server works: [alpha-hosting.md](alpha-hosting.md). The CLI that makes one spawn on a computer:
[spawn.md](spawn.md).

Commands marked **server** run as the deploy user on the alpha server, from your home folder
(`cd ~`: [why](alpha-hosting.md#deploy-a-new-version)); **Mac** ones run in this repository.
**Nothing in this file is a secret, and none may become one**: the repository is public. The
values you type into `/opt/genial/.env` are written by you, in an editor on the server, and
never pasted into a chat, an issue, a commit, a command line or a log. Claude never sees them.

## What exists, and what nobody has seen yet

Merged and tested (CI, fakes): the API (spawn, looks, choice, push tokens, plans, Sparks, extra
posts, nudges), the dispatcher and its phases, the look check, the import, the intro and its
review, entitlement-driven posting, the app's flow, the `/spawns` admin page and the kill
switch. **Never run on the server, and not seen end to end by anyone through the app:**

- The paid pipeline in one piece. A first paid run of the spawn CLI has been made on a computer: it
  drew six looks, which led to the short LoRA prompt of [ADR 0045](../decisions/0045-short-lora-prompt.md)
  (checked by a 3-image A/B). The repository doesn't show a run of everything after that change (the
  angles from references, the voices, the Kling intro), so the cost of one whole spawn is still an
  estimate (below), and the recorded fixtures the plan wanted (PR 8) don't exist. Ask for what the
  first run covered and what it cost before relying on the figures.
- The LoRA with references (`edit-image/lora`), which the angles need, was untested when it was
  handed over ([the handoff](../handoff/style-lora-for-session-1.md#what-was-tested-and-what-wasnt)).
- **Push notifications are never sent.** The app registers its token and the API stores it, but
  nothing sends a push (plan PR 8). The app finds out by polling while it is open, and a person who
  closes it sees their looks next time they open it.
- A nudge is only a soft hint in the genial's next post plan (the Plan step reads its oldest unused
  ones): it changes what the next post is about, nothing else
  ([the handoff](../handoff/spawn-genials-for-session-1.md#contract-0180-2026-12-13-plans-sparks-extra-posts-and-nudges-simulated)).
- The app build with spawning, plans and Sparks has **not been published** to testers.

## Decide before you start

1. **Who may spawn at first.** A genial is hidden until you approve its intro in the admin queue, so
   you choose which ones ever go public. Sign-up is open, but only spawners (a tester code, or made one in
   the admin tool's Spawner codes page) can start a spawn: one genial each, one at a time, each a
   paid run for you. Turn the switch on only while you are watching
   ([alpha-testers.md](alpha-testers.md#sign-up-and-spawner-codes)).
2. **The caps** (step 3). The defaults are below. For the first days a lower daily pool is wise.
3. **Every plan is yours to give.** Plans and Sparks are simulated (nothing is charged), so on the
   alpha **people can't start a plan or buy Sparks themselves**: `API_SIMULATED_PURCHASES` is off
   (the default), the API answers `403 purchases_disabled`, and the app shows "Plans are granted by
   the team during the alpha" instead of Buy. You grant them in the admin tool (step 9). A video costs
   about USD 3.9, so a Superstar genial is about USD 118 a month, and a spawned genial's post runs
   are limited by their entitlements, **not by EUR caps**: the only backstop is the global daily
   budget (`GENAI_DAILY_BUDGET_EUR`, which the five house genials share)
   ([ADR 0043](../decisions/0043-posting-by-entitlements.md)). Grant few, small plans, watch the
   Costs page, and pause a genial in the admin if needed. Spending Sparks you granted (a nudge, an
   extra photo for 5, an extra video for 40) stays the owner's, in the app: each extra video is
   about USD 3.9 too.
4. **Moderation on means more than spawning.** It also judges every human comment and username with
   Claude Haiku (paid, a fraction of a cent each, capped at 2,000 calls a day by default), which
   today are not judged on the alpha.

## 1. Look at the server first

**Server:**

```sh
cd ~
/opt/genial/live/scripts/alpha/deploy.sh status      # current and previous release, and the services
/opt/genial/live/scripts/alpha/compose.sh run --rm tools alembic current
/opt/genial/live/scripts/alpha/backup.sh list        # a recent backup must exist
```

Write down the current release and migration: they are the way back (step 11). If the server is
at migration 0032 or older, migrations 0033 to 0044 (step 2) all come at once.

## 2. Pick the release to deploy

Deploy **the newest commit of `main` that CI published**, as long as it contains `cb9187032329579287b83ea48c65a94627fb53bd` (the merge of #346: the last
piece of spawning, plans and Sparks). The server keeps only the images of the last 2 commits of
`main`, so an older sha may no longer exist. **Server:**

```sh
git -C /opt/genial/repo fetch origin
git -C /opt/genial/repo log origin/main --oneline -5
git -C /opt/genial/repo merge-base --is-ancestor cb9187032329579287b83ea48c65a94627fb53bd <the sha you picked> && echo contains it
```

A sha that CI has not published (its `publish` job) is refused by the deploy with a missing image.

### Migrations to expect

`deploy.sh` backs up, then migrates, by itself. Expect **one head, 0044**, in this order (all add
tables or columns; none drops or rewrites data). `alembic current` after the deploy must say
`0044 (head)` (or the highest number on `main`).

| | What |
|---|---|
| 0033 | `archived_at` and its columns on personas (archiving genials) |
| 0034 | `owner_user_id`, `owner_show_credit` on personas |
| 0035 | `spawn_id` on cost events: the spawn pool, apart from the agents' budgets |
| 0036 | the spawn tables: spawns, looks, voices, attempts, ticket events, approvals, jobs |
| 0037 | `show_credit` on spawns |
| 0038 | the pipeline's own state on a spawn |
| 0039 | `push_tokens`; the idempotency key and refusal on spawn attempts |
| 0040 | `platform.switches`, with the `spawns` row seeded **off** |
| 0041 | `agent.personas.published_at`: **every existing genial is set public now** (the five stay visible) |
| 0042 | `genial_entitlements`, `entitlement_claims` |
| 0043 | `sparks_ledger`, `genial_nudges` |
| 0044 | the ledger's reason `grant` (the team's Sparks) |

If the migration fails the deploy stops before restarting anything and says so: nothing is
half-applied except what Alembic reports. Don't continue; read step 11.

## 3. Settings you write by hand

Open `/opt/genial/.env` on the server (`nano`), and set the following. `alpha.env.example` has the
names. Leave anything not listed as it is. Keep a copy of the file in your password manager.

| Setting | Value and where it comes from |
|---|---|
| `FAL_KEY` | **A new key**, made on fal's dashboard, with a spending limit. If the key is limited to models, it must allow all of: `kling/v4/reference-to-video`, `fal-ai/kling-image/o3/text-to-image`, `fal-ai/kling-image/o3/image-to-image`, `fal-ai/kling-video/create-voice`, `fal-ai/elevenlabs/text-to-voice/design/eleven-v3`, `fal-ai/qwen-3-tts/voice-design/1.7b`, `blackforestlabs/flux-3/klein/base/text-to-image/lora`, `blackforestlabs/flux-3/klein/base/edit-image/lora`. (The trainer isn't needed on the server.) |
| `GENAI_STYLE_LORA_URL` | The weights' address: `lora_url` in `lora.json`, in the folder of the training run on your Mac (`.style-runs/20261213-084713-lora/`, in the style worktree). Never written anywhere else: fal's CDN is public and so is this repository. See the check below. |
| `API_S3_ACCESS_KEY_ID`, `API_S3_SECRET_ACCESS_KEY` | A second R2 token, **Object Read only**, limited to `genial-media-private` ([media.md](media.md#cloudflare-r2), step 5; ADR 0041). Never the agents' key. The secret is shown once. |
| `GENAI_SPAWN_DAILY_USD` | The spawn pool a day, in USD, apart from the agents' budgets. Empty means **30**. Suggestion for the first days: 10 (about three spawns). |
| `GENAI_SPAWN_CAP_USD` | The most one spawn may cost. Empty means **9.50** (ADR 0051 and 0082: a spawn may make 3 voice clips of 10 s). |
| `GENAI_SPAWN_VOICE` | `elevenlabs` (empty) or `kling`: the voice from a clip of the genial. `kling` only once the app has that screen. |
| `GENAI_SPAWN_HOLD_USD` | Kept in the pool when a person picks, so that a picked spawn never fails on a cap. Empty means **3.10**: the worst case of the finish and the intro with a voice from a clip (ADR 0051), the intro's music track included (USD 0.15, ADR 0046). |
| `GENAI_SPAWN_REMAKE_USD` | What a rejected intro's one free remake adds. Empty means **2.5**. The hard total of one spawn is the cap plus this. |
| `GENAI_SPAWN_MAX_RUNNING` | Spawns being made at once. Empty means **3**. |
| `GENAI_SPAWNED_MONTHLY_EUR` | What a spawned genial's replies and reflection may cost a month. Empty means **0.50**. |
| `GENAI_USD_TO_EUR` | Already `0.86`: keep it. |
| `MODERATION_TOKEN` | New: `openssl rand -hex 32` (step 4). |
| `API_MODERATION_BACKEND` | `remote` (step 4). |
| `COMPOSE_PROFILES` | Add `moderation`: `db,temporal,web,worker,admin,moderation` (step 4). |
| `GENAI_MODERATION_DAILY_CALLS` | Empty means 2,000 a day. A day over it, a spawn form is refused (503), comments publish unjudged. |
| `API_SIMULATED_PURCHASES` | **`false`** (the default, and what the template says): nobody can start a plan or buy Sparks themselves. `POST /me/sparks/purchases` and `PUT /me/genials/{handle}/plan` answer `403 purchases_disabled`, and the app hides Buy and says the team grants. Leave it off for the whole alpha: a plan costs real money to post for. Spending Sparks you granted stays allowed. |
| `API_SHARING_ENABLED` | **`false`** (the default, and what the template says): share links are not made, because `API_SHARE_BASE_URL` has no public address that opens anything yet. Both share endpoints answer `403 sharing_disabled` (nothing is counted) and the app hides Share, from `GET /config`. Turn it on only once the link domain exists and opens the post or profile (then also set `API_SHARE_BASE_URL`). |
| `API_SPAWNS_PAUSED` | `false`. It is a second, stronger kill switch (`503 spawns_paused` whatever the admin's switch says). Set it to `true` to close spawning at once without the admin tool. |
| `GENAI_SCHEDULES_ENABLED` | Already `true` since go-live. A spawned genial posts only with it on. |
| `GENAI_LLM_BACKEND`, `GENAI_MEDIA_BACKEND` | Already `litellm` and `fal`: keep them. With the fake ones the worker would give testers placeholder looks, and `replicate` can't make a spawned genial. |

Already in place and used by spawning: `ANTHROPIC_API_KEY` (the form judge, the persona, the look
check), the Langfuse keys, `GENAI_S3_*` and the Cloudflare ones (files), and `GENAI_ADMIN_TOKEN`.

**The fal key replaces the old one**, so follow [rotate-api-key.md](rotate-api-key.md)'s order: new key
in, deploy the same release, check, **then revoke the old key** on fal's site, and look at fal's usage
for calls you don't recognise. fal's price lookup is refused for this server's key ([archived session-1](../handoff/archive/session-1.md),
"Open items"): the ledger counts our own prices, so compare the Costs page with fal's dashboard.

**Check the LoRA file** (Mac): the address serves the file we trained, without printing the address:

```sh
cd <the style worktree>/.style-runs/20261213-084713-lora
curl -sL "$(python3 -c 'import json; print(json.load(open("lora.json"))["lora_url"])')" | shasum -a 256
```

The result must be `dbeb5cbfcb7f312496d56342099871bf8039a00b9b74421de1122a9fbfdd39b1`, the sha256 of
the file in the [handoff](../handoff/style-lora-for-session-1.md#the-lora). If it isn't, or the
address is dead, upload `lora.safetensors` again and use the new address: only this variable changes.

## 4. Moderation service

Spawning needs it: a form is judged as a `spawn` and **fails closed**, so without the service every
form and every nudge is a `503 moderation_unavailable`. With it off the app can't spawn at all.

The settings are in step 3 (`MODERATION_TOKEN`, `API_MODERATION_BACKEND=remote`, `moderation` in
`COMPOSE_PROFILES`). It runs in the same image as the worker, reaches only the model and the cost
ledger, and publishes no port. Its answer is the API's only way to a verdict: its token goes only
from the API to it.

## 5. Deploy

**Server**, once `.env` is ready, from your home folder, with the sha of step 2:

```sh
cd ~
/opt/genial/live/scripts/alpha/deploy.sh <sha>
```

It takes a backup, migrates, starts the services (the new `moderation` one with them), creates the
schedules `platform-spawn-dispatch` (every 10 s) and `platform-entitled-posts` (every 5 min) and checks the
worker stays up. Then:

```sh
cd /opt/genial/live/scripts/alpha
./deploy.sh status
./compose.sh run --rm tools alembic current          # 0044 (head)
./compose.sh ps                                       # api, worker, admin and moderation: healthy / running
./compose.sh logs --since 10m worker                  # no traceback
./compose.sh logs --since 10m moderation
```

**The `spawn-runs` volume must belong to the worker's user.** A spawn keeps its files in `/data/spawn`
(`GENAI_SPAWN_DIR`, set in the image). An image from before this was fixed (the first real spawn, Elias,
failed with `Permission denied: '/srv/services/agents/.spawn'`) leaves the volume owned by root. Once,
on the server, after the deploy:

```sh
docker volume ls | grep spawn-runs                    # the volume's real name, e.g. genial_spawn-runs
IMAGE=$(docker inspect --format '{{.Config.Image}}' "$(cd /opt/genial/live/scripts/alpha && ./compose.sh ps -q worker | head -1)")
docker run --rm --user root -v <that name>:/data/spawn --entrypoint sh "$IMAGE" -c 'chown -R 10001:10001 /data/spawn'
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm --no-deps worker sh -c 'echo "$GENAI_SPAWN_DIR"; touch /data/spawn/.t && rm /data/spawn/.t && echo writable'
```

It must print `/data/spawn` and `writable`.

## 6. Free smoke test

Nothing here calls a paid model. Do them in order and stop at the first that fails.

1. **The switch is off.** **Server:**
   `./compose.sh run --rm tools python -m genai_social.spawn.switch status` says `spawns: off`. The
   admin tool's **Spawns** page says the same, with no spawns yet. (Migration 0040 seeds it off: nothing
   is made until you turn it on.)
2. **The settings are there**, printing only whether, never what:

   ```sh
   ./compose.sh run --rm tools python -c "
   from genai_social.settings import get_settings
   from genai_social.spawn.config import load_spawn_config
   from genai_social.spawn.style import load_style
   s = get_settings()
   load_style(load_spawn_config(), s.style_lora_url.get_secret_value() if s.style_lora_url else '')
   print('style ok; fal key set:', s.fal_key is not None, '; llm', s.llm_backend, '; media', s.media_backend)
   "
   ```

   It must print `style ok; fal key set: True; llm litellm; media fal`. A missing or non-https
   LoRA address raises `StyleNotReady` here instead of in the middle of a person's spawn (the worker
   itself starts without it: the first spawn phase, and the first photo of a spawned genial, fail).
3. **The whole pipeline, with the fakes** (free). The fake backends, local storage and scratch folders
   are set for this one command, so nothing reaches fal, the buckets or the real asset folders (without
   the storage lines, the fake pictures would be uploaded to the private bucket). It reads the
   database (the handles taken) and writes nothing to it:

   ```sh
   ./compose.sh run --rm \
     -e GENAI_LLM_BACKEND=fake -e GENAI_MEDIA_BACKEND=fake -e GENAI_MEDIA_STORAGE=local \
     -e GENAI_MEDIA_DIR=/tmp/smoke/media -e GENAI_ASSETS_DIR=/tmp/smoke/assets \
     -e GENAI_SPAWN_DIR=/tmp/smoke/runs \
     -e FORM='{"name": "Livia", "age": 24, "gender": "woman", "look": "24, wavy chestnut hair, freckles, olive jacket, red backpack", "personality": "Curious and clumsy, always sure the next wrong turn is the right one.", "voice": "bright, quick, laughs at herself", "story": "A beginner backpacker on her first solo trip who keeps getting lost.", "city": "Lisbon", "confirmed": true}' \
     tools sh -c '
       mkdir -p /tmp/smoke && printf "%s" "$FORM" > /tmp/smoke/form.json
       for c in "new /tmp/smoke/form.json" looks "pick 2" angles voices "pick-voice 2" "intro --silent" report; do
         python -m genai_social.spawn $c || exit 1
       done'
   ```

   Every step ends with `cost so far USD 0.0000`, and the last one with `wrote .../report/index.html`.
   It proves the image, the configuration and the LoRA address. The container is thrown away with
   its files.
4. **The moderation service answers.** `./compose.sh ps moderation` says healthy. (A real verdict
   costs about USD 0.0001: the first one is the first form.)
5. **The schedules exist and run.** In the Temporal UI (over Tailscale): `platform-spawn-dispatch`
   and `platform-entitled-posts` are listed and not paused. With the switch off the dispatcher
   starts nothing.
6. **The API refuses purchases, and says so.** Signed in on the new app ([step 7](#7-the-app)), Plans and
   Sparks shows "Plans are granted by the team during the alpha" and no Buy button. (From a computer
   the same: `PUT /v0/me/genials/<handle>/plan` answers `403` with code `purchases_disabled`.)
   If it shows Buy, `API_SIMULATED_PURCHASES` is on: turn it off and redeploy before the switch.
   In the same app there is **no Share** on a post or a profile (`API_SHARING_ENABLED` is off: its
   links have no public address yet). If Share shows, turn the setting off and redeploy.
7. **The API says paused.** Install the app build with spawning ([step 7](#7-the-app)) and, signed in,
   submit the spawn form: it must answer "New genials are paused for a moment" (`503 spawns_paused`,
   before the judge: nothing is paid and nothing is kept). If you skip step 7, this is the one thing not
   checked.
8. **The private files route.** First, that Caddy lets it through (free; the first real spawn's looks
   showed as placeholders because it didn't): `curl -si "https://$API_DOMAIN/media/spawn/1/x/00000000-0000-0000-0000-000000000000.png" | head -12`
   must answer `404` with `content-type: application/problem+json` and a JSON body (the API said it),
   not an empty `404` (`content-length: 0`: Caddy did). With the API's read key in place, a spawn's looks
   can show: it is only provable on a real spawn (step 9). If the read key is missing or wrong, the looks come back
   as `files_unavailable` (503) and the API's log says `403`, with no key in it.

### New voices for a spawn that waits at the pick

The person's button is `POST /spawn/genials/{id}/voices` (twice at most). Until the app has it, the owner can
do the same from the server, with the estimate first (nothing is paid by this command: the worker makes the
call when the switch is on):

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.spawn.redo_voices <spawn id>          # the estimate only
./compose.sh run --rm tools python -m genai_social.spawn.redo_voices <spawn id> --go     # after your go
```

The spawn goes `creating`, then back to `looks_ready` in about a minute with three new voices (the looks
are kept) and the person reloads the pick screen. `./compose.sh logs --since 5m worker` has no traceback.

### An intro that could not be finished (the video is paid for)

If the intro phase fails after Kling made the video, the genial stays hidden with no intro, nothing is queued,
and the ticket stays consumed (`status spawned, intro pending`). Music no longer causes this (it falls back to the
video without music), but anything else can. The video job is saved, so the phase continues from it and never
sends Kling again:

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.spawn.redo_intro <spawn id>          # what was paid, is the video stored
./compose.sh run --rm tools python -m genai_social.spawn.redo_intro <spawn id> --go     # queue the intro again
```

It refuses a spawn with no stored video (that would pay again) unless the intro stopped at its **script** (below).
Only the music can cost (USD 0.15 for a new track, when the pool has no free window); it goes to your review queue
when the spawns switch is on.

**The script was refused every time.** The script is written first, up to 3 times (a cent or two each), and checked
before the plan and the video are paid for. If every attempt is refused the intro stops there: no video was ever
sent, the genial stays hidden (`intro pending`), nothing is queued, and nothing retries by itself. The same command
without `--go` prints every attempt in full (the model's text, its word count, each check and its verdict, passed
ones too); with `--go` the worker writes the script again (up to 3 more calls), then the plan, then the video as the
first time, within the spawn's cap. The worker's log has the same lines (`intro script, attempt 1 of 3`).

### Draw only some angles of a genial again

When Side or Full length came back as a copy of the front (the admin's Today page says "an angle that still looks
like their front", or you see it on the phone):

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.spawn.redo_angles <handle> --only side,front_full                       # the worst case, nothing sent
./compose.sh run --rm tools python -m genai_social.spawn.redo_angles <handle> --only side,front_full --go --max-usd 0.30  # send
```

Each angle is drawn with the stronger prompts, measured against the front and drawn once more by itself if it is
still a copy (the spend gate counts the worst case: 2 angles need a cap of USD 0.27, about USD 0.08 to 0.15 really).
The app's picture and the persona's reference files (so the next video) are replaced; the old files are kept next to
them as `<name>.replaced-N.png`. It runs inside the spawn's own cap: if that has no room left it says so and sends
nothing.

The tools container has the persona-assets volume but not the spawn-runs one (a spawn's run folder is only in the
worker), so the references are read from the persona's own assets first and the run's folder only after them: the
worker's media client does the same, so the next video (a remake of the intro, say) reads the new pictures. The dry
run (no `--go`) checks first that every reference file opens, the way a paid call opens it, and that the folder they
are put in takes a file; if not it says why in one line and does not offer `--go`. A failure is one line that says
whether anything was paid, and what was and was not replaced.

### Choose the intro's script yourself

The intro is the genial presenting themselves (first name, situation, what they want, one honest feeling). To see
3 candidates for a genial that exists and pick one or type your own, before a remake or a resumed intro:

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.spawn.script_preview <handle>                     # the estimate only
./compose.sh run --rm tools python -m genai_social.spawn.script_preview <handle> --go --max-usd 0.07  # 3 candidates, then pick (1-3) or type
./compose.sh run --rm tools python -m genai_social.spawn.script_preview <handle> --text "Hey, I'm ..."  # your own text, free
```

One call (about USD 0.003, worst case USD 0.022). The text you choose is saved as the genial's intro script: the next
intro, a remake (after you reject one) or `spawn.redo_intro <id> --go`, says exactly that, word for word. Run it
with a terminal (no `-T`) to be asked which one.

### A spawned genial's post was dropped

After the deploy that includes migration 0051, run `sync_schedules --apply` once: genials approved before had
"paused" in their persona file, which paused their reply and reflection schedules.

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.agents.workflows.sync_schedules          # the plan
./compose.sh run --rm tools python -m genai_social.agents.workflows.sync_schedules --apply  # unpause them
```

The next post starts by itself inside the genial's active hours (12 to 18 in its own city), one slot after the dropped
run ended. To start one now (a paid run):

```sh
./compose.sh run --rm -T tools python - <<'PY'
import asyncio
from sqlalchemy import text
from genai_social.agents.workflows.common import TASK_QUEUE
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.db.engine import create_engine, create_sessions
from genai_social.settings import get_settings
from genai_social.temporal_client import connect

HANDLE = "elias_builds"

async def main():
    engine = create_engine(get_settings().database_url)
    async with create_sessions(engine)() as session:
        persona = await session.scalar(text("SELECT id FROM agent.personas WHERE handle = :h"), {"h": HANDLE})
    await engine.dispose()
    client = await connect()
    run = await client.start_workflow(PostWorkflow.run, persona, id=f"post-{HANDLE}", task_queue=TASK_QUEUE)
    print("started", run.id, run.result_run_id)

asyncio.run(main())
PY
```

### Posts stopped after three drops

After 3 post runs in a row are dropped, a genial's posts stop (replies go on) and you get an alert. Look at why on
the admin's Costs page, fix it, then:

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.posting status
./compose.sh run --rm tools python -m genai_social.posting resume <handle>
```

### The whole picture of a genial made before it existed

A spawned genial made now has its whole picture (the look, uncropped) for the large view of its profile; one made
earlier shows the square avatar until this has run (free: it re-encodes a file we already have and puts it in our
buckets). Safe to repeat.

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.spawn.pictures          # who has none
./compose.sh run --rm tools python -m genai_social.spawn.pictures --go     # make them (and publish the public ones)
```

### Fixing a genial's pin by hand

A genial's map pin and its profile place are one row. If a city did not resolve (the agents' log says
`matched no city`), set it from the server; free, and nothing is saved without `--go`:

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh run --rm tools python -m genai_social.places set <handle> "New York City"          # what it would be
./compose.sh run --rm tools python -m genai_social.places set <handle> "New York City" --go     # save it
```

**A genial that lost its home city.** A story that named only the country used to move the pin to the country's
centre and drop the city (Elias: "United States"). It no longer does: the same country with no city keeps the city
and the pin, and only another city or country moves it. For the genials it already happened to (free, no model):

```sh
./compose.sh run --rm tools python -m genai_social.places repair          # before and after, nothing saved
./compose.sh run --rm tools python -m genai_social.places repair --go     # put them back on their home city
```

`repair <handle>` does one genial. It only touches a pin that sits on the centre of the home city's own country; a
genial that really moved is left alone.

It is looked up in our own data like the form's city, and it refuses a place that is only a country.

**Home cities for the leaderboard's city tab** (ADR 0081). Each story update keeps a genial's home city in
`platform.agent_homes`; once after the deploy of contract 0.34.0, save them for every genial (free, no model):

```sh
./compose.sh run --rm tools python -m genai_social.places homes          # each genial's home city, nothing saved
./compose.sh run --rm tools python -m genai_social.places homes --go     # save them
```

A home that is only a country has no city tab.

## 7. The app

The app last published to testers (`7a4272b`, [archived session-2](../handoff/archive/session-2.md)) has none of spawning, plans or Sparks. **Publishing is your
call** ([alpha-testers.md](alpha-testers.md#publish)): from an up-to-date `main` on your Mac,
`scripts/app-publish.sh "spawn, plans and Sparks"`. Testers get it by reopening the project. The
app registers a push token when it can (not in a simulator, nor in Expo Go on Android); nothing
is sent today either way.

Before you publish, spawning being off, the app shows "paused" to everyone: publishing it first is
safe.

## 8. Turn the switch on

Only now, with the owner watching. Either the admin tool's **Spawns** page (a reason is required), or
**server**:

```sh
./compose.sh run --rm tools python -m genai_social.spawn.switch on --reason "going live" --by "<your name>"
```

New spawns are accepted at once; nothing already running was started. To stop:
[step 11](#11-stop-and-go-back).

## 9. The first real spawn (paid: your "go" first)

This is not part of the free test. It is the first spawn through the real API, worker and app. **Before
anything is sent, say what it costs and wait for the owner's explicit go** (CLAUDE.md): the models, the
number of calls and the estimate. From the plan (section 6), at fal's listed prices (the figures predate ADR 0045's prompt, which doesn't change the price of an image):
moderation 0.0002 + persona 0.0011 + 3 LoRA looks 0.105 (+3 redraws 0.105) + about 6 checks 0.12 +
eleven-v3 0.0204 (+ top-up 0.0204 + Qwen 0.0367) + 3 angles 0.105 (+3 redraws 0.105) + about 6 checks
0.12 + `create-voice` 0.007 + plan 0.003 + Kling 15 s 2.355 + intro check 0.02. **Expected about USD
2.6, worst about USD 3.1.** The ledger's own hold for one spawn is `GENAI_SPAWN_CAP_USD` (9.50), plus
2.5 if you reject the intro once. With music on, add the intro's track (USD 0.15, MiniMax Music 2.6): expected about USD 2.75, and the pool's hold is 2.75.

With your own account in the new app:

1. Spawn a genial. Watch **Costs → Spawns** and the admin's **Spawns** page: the spawn goes `creating`
   (about 2 min), `looks_ready` (three looks, three voices), and you pick; then `spawning` (angles,
   import, 2 to 4 min) and `spawned`. The genial is **hidden**: it is in no list, search or map, and
   only you see it in My genials.
2. Look at the looks and the angles as a person would: the look check should have dropped bad ones, and
   the **angles are the first time the LoRA is used with references**. If they are wrong, switch off
   (step 11) before a second spawn.
3. A few minutes later its intro video (Kling, 15 s) is **in the admin's review queue** like any post.
   Approve it: that makes the genial public, activates it, and starts its ticket (one photo a week for
   four weeks). Reject it to try the one free remake. A second rejection archives the genial.
4. Grant yourself what you want to test, in the admin tool: the genial's page, **Plan and Sparks:
   granted by the team** (it appears for a genial that has an owner): **Start this plan now** (a plan,
   a number of days, a reason; the genial must be public) and **Give Sparks to @owner** (an amount and
   a reason). Each is logged with your name and the reason (the genial's timeline: `grant_plan`,
   `grant_sparks`; the ledger line says "by <you>"). A granted plan replaces the one that runs, and
   the genial posts within about 5 minutes; grant only a plan you are ready to pay posts for (step
   "Decide", point 3). In My genials the plan, "left this week" and Sparks show as the app reads them.
5. Compare **Costs** with fal's dashboard, and write the real total in this file's PR.

If it went well, leave the switch on; tell testers and send them their spawner codes (step "Decide").

**The genial is real**: it exists in the database and the buckets, and its posts are public once
approved. To take a test genial down: [archive-genials.md](archive-genials.md) with its handle
(a dry run first).

## 10. Watching

For the first days: the Costs page every day (the spawn pool apart from the agents'), the admin's
**Spawns** page (statuses, failures), the review queue (intros wait up to 72 h), and
`./compose.sh logs --since 1h worker`. A spawn stuck in `creating` more than 15 minutes or in `spawning`
more than 30 minutes fails by itself as `timed_out` and its ticket is refunded. A person who spawns
and never picks is `expired` after 72 h. Candidates that were not picked are deleted after 7 days and
the form's text blanked after 30.

## 11. Stop, and go back

From the quickest to the most drastic. Each one is enough on its own for what it says.

| To | Do | Effect |
|---|---|---|
| Stop new spawns and every phase's next paid call | Admin **Spawns** page, or `spawn.switch off --reason ... --by ...` (above) | Immediate. Spawns in progress are paused ("we'll finish soon") and go on when it is on again. Time off doesn't count towards their timeouts. |
| The same, without the database or the admin tool | `API_SPAWNS_PAUSED=true` in `.env`, then `cd ~ && deploy.sh <current sha>` | The API answers `503 spawns_paused` before judging. The dispatcher still runs phases already queued: switch off too. |
| Stop spawned genials posting | Pause the genial in the admin, or `GENAI_SCHEDULES_ENABLED=false` and redeploy the same sha (this also pauses the five house genials) | No paid post. Their daily life stays within EUR 0.50 a month. |
| Stop a plan or Sparks having an effect | There is no switch: end the plan's lines (`valid_until`) in `platform.genial_entitlements`, or pause the genial. Nobody can start a plan themselves while `API_SIMULATED_PURCHASES` is off; granted Sparks already given can still be spent. | |
| Stop judging (and so spawning) | `API_MODERATION_BACKEND=off`, redeploy | Every spawn and nudge is a `503`; comments and usernames go through unjudged again. |
| Go back to the house style (no LoRA) | A change to `[style] kind = "house"` in `services/agents/config/spawn.toml`, through a PR, then deploy | A commit, not a setting: the LoRA address alone changes only where the file is. |
| A bad release | `cd ~ && /opt/genial/live/scripts/alpha/deploy.sh rollback` | The previous release, **the database left as it is**. Migrations 0033 to 0044 only add, so an older release runs on them. **Once a spawned genial exists, never go back to a release before #339 (`4cd431c1f68e3120db094626132b71dbcdb8b24b`):** it doesn't know `published_at`, and a genial still waiting for your approval would be public. Roll forward, or archive it first. |
| A bad migration or corrupt data | [Restore](alpha-hosting.md#restore) the backup `deploy.sh` took (`backup.sh list`) | **Everything written since is lost**: spawns, ticket events, Sparks. Pause the schedules first (paid work may be repeated). |

Money already spent is not refunded by any of these: the provider keeps it. The ledger's refunds are
only about the (simulated) ticket.

## What changes when it is on

- A person's spawn costs you about USD 2.6; they can start 2 a day, one at a time, and the pool
  stops at `GENAI_SPAWN_DAILY_USD`. Blocked forms count (each is a paid judgement).
- Nothing becomes public until you approve its intro.
- An approved genial posts once a week for four weeks on its ticket, and more if you grant it a
  plan, each photo post a few cents and each video about USD 3.9 (cost under
  [ADR 0043](../decisions/0043-posting-by-entitlements.md)). Its posts wait for your review like any
  other.
- Plans and Sparks stay simulated, and granted by you, until a payment provider is chosen
  ([ADR 0044](../decisions/0044-sparks-ledger-and-simulated-purchases.md)): then
  `API_SIMULATED_PURCHASES` goes away for a real purchase, and the grants stay for gifts.
