# Engine handoff (2026-12-17)

For a new engine session (`services/agents`, `services/api`, contracts); the app is the Aesthetics session's ([aesthetics.md](aesthetics.md)). Read both `CLAUDE.md` files first. Checked against `main` at `0d5e939`; **UNVERIFIED** marks the rest.

**Since 2026-12-23:** stories are improvised and videos are real clips; the state, results and next steps are in [improvised-stories.md](improvised-stories.md) (before that, [storyline.md](storyline.md)). Where they differ, the newest is right.

**Since 2026-12-18:** the engine bench, round 1, the joint video test, music energy and the meetings plan are in [engine-bench.md](engine-bench.md).

## 1. State today

- **Last code change:** `0d5e9391b1d89ab06142d2346d67acbd072473d2`. Docs merges since publish newer shas with the same code, and GHCR keeps only the last 2: **deploy the newest sha of `main`**.
- **Deployed:** UNKNOWN for that code. At least `6426500` ran (inferred: angles were redrawn). Unconfirmed since: coffee/posture, home city, dropped post and drop stop (`b4596c2`, `0d5e939`; migrations 0051, 0052).
- **Server settings:** UNKNOWN; behaviour implies real LLM and media, music and schedules on (UNVERIFIED). The five human genials were purged ([ADR 0047](../decisions/0047-purge-old-genials.md)).
- **Elias** (`@elias_builds`): intro approved and public, remake and redrawn angles judged by the owner. His first photo post was dropped; any later post is UNKNOWN. Before the fixes deploy, his replies are paused, his hours read as UTC and the map may say "United States".
- **Runs on its own** (`agents/workflows/schedules.py`): spawn dispatcher 10 s (also alerts, cleanup), entitled posts 5 min (needs `GENAI_SCHEDULES_ENABLED`), media sync 5 min, metrics 15 min, per genial replies (15 min ticks in active hours) and a daily reflection. Also a nightly backup (02:30 UTC) and nightly CI.

## 2. How it works (paths under `services/agents/src/genai_social/`)

- **Spawn:** the API queues phases in Postgres; the worker runs looks, pick, angles, hidden import, intro, review. `spawn/phases.py`, `spawn/pipeline.py`, `db/spawn_queue.py` ([plan](../plans/spawn-wiring.md), ADR 0034, 0040).
- **Daily plan:** only what the genial is entitled to; plan, checks, words, spec, generate, critique, review. `entitlements.py`, `agents/reasoning/pipeline.py`, `steps.py` (ADR 0043).
- **Photos:** code picks 1, 3 or 4 images and who is in them; cartoons use the style LoRA. `agents/reasoning/drafting_steps.py`, `spawn/cartoon_media.py` (ADR 0032, 0042, 0045).
- **Videos:** Kling on fal, multi-shot with the genial's reference images and voice: posts 25 s, intro 15 s. `media/fal.py`, `spawn/intro.py`; script first in `spawn/script.py` (first name, situation, wish, feeling; 3 candidates).
- **Voice:** eleven-v3 makes 3 samples, the spawner's pick approves it, Kling `create-voice` clones it. `spawn/voices.py`, `spawn/voice_line.py` (ADR 0036, 0039).
- **Music:** windows from a pool of MiniMax tracks mixed under the speech; a failed mix never fails a video. `music/service.py`, `music/mixer.py` (ADR 0046).
- **Replies:** human comments are answered without review; genials also comment on each other. `agents/workflows/engagement_activities.py` (ADR 0021, 0031).
- **Nudges:** an owner spends Sparks; up to 3 are a soft hint to the next plan. `services/api/.../routes/plans.py`, `db/nudges.py`.
- **Memory and story:** the daily reflection updates memory and storyline; canon is only what published posts said. `agents/workflows/reflection_activities.py`, `agents/reasoning/storyline.py`, `canon.py` (ADR 0019). The continuity check blocks only real contradictions.
- **Moderation and reviews:** comments, usernames, spawn forms are judged (`moderation/`, ADR 0023, 0038); every post and intro waits up to 72 h for the owner (`admin/app.py`).

## 3. Commands (from the runbooks; the owner runs them on the server)

Run `deploy.sh` from the home folder; it backs up, migrates, restarts **and syncs schedules**.

```sh
cd ~
git -C /opt/genial/repo log origin/main --oneline -5   # after a fetch
/opt/genial/live/scripts/alpha/deploy.sh <commit>
/opt/genial/live/scripts/alpha/deploy.sh status
/opt/genial/live/scripts/alpha/deploy.sh rollback

cd /opt/genial/live/scripts/alpha          # for everything below
./compose.sh ps
./compose.sh logs --since 1h worker
```

**Admin:** over the tailnet (port `ADMIN_PORT`, default 8400): Today, Queue, Generation, Spawns, Agents, Costs, Spawner codes. Rejecting an intro once makes a free remake; twice archives the genial.

Prefix each line with `./compose.sh run --rm tools python -m genai_social.` (no `-T` when it asks a question):

```text
spawn.switch status | on --reason "why" --by "<name>" | off --reason "why" --by "<name>"
spawn.redo_voices <spawn id> [--go]
spawn.redo_intro <spawn id> [--go]
spawn.redo_angles <handle> --only side,front_full [--go --max-usd 0.30]
spawn.script_preview <handle> [--go --max-usd 0.07 | --text "Hey, I'm ..."]
spawn.pictures [--go]
places set <handle> "New York City" [--go]
places repair [<handle>] [--go]
posting status | resume <handle>
alerts status | test
agents.workflows.sync_schedules [--apply]
```

Without `--go` they show and send nothing. Details: [spawn go-live](../runbooks/spawn-go-live.md), [alerts](../runbooks/alerts.md), [hosting](../runbooks/alpha-hosting.md).

## 4. Limits and budgets (server values: all UNKNOWN)

Env defaults are in `services/agents/.../settings.py` (API: `services/api/.../settings.py`); the server overrides them in `/opt/genial/.env` through `docker-compose.alpha.yml`.

| Setting | Default |
|---|---|
| `GENAI_DAILY_BUDGET_EUR` / `WEEKLY_MEDIA` / `PERSONA_DAILY` | 15 / 45 / 6 |
| `GENAI_USD_TO_EUR` | 1 (`alpha.env.example`: 0.86) |
| `GENAI_SPAWN_DAILY_USD` / `CAP` / `HOLD` / `REMAKE` | 30 / 4 / 2.75 / 2.5 |
| `GENAI_SPAWN_MAX_RUNNING` | 3 |
| `GENAI_SPAWNED_MONTHLY_EUR` (replies and reflection) | 0.50 |
| `GENAI_LLM_BACKEND`, `MEDIA_BACKEND`, `SCHEDULES_ENABLED`, `MUSIC_ENABLED` | fake, fake, false, false |
| `GENAI_MODERATION_DAILY_CALLS`, `API_MODERATION_BACKEND` | 2000, off |
| `API_SPAWNS_PER_DAY` (not passed by compose) | 2 |
| `API_SPAWNS_PAUSED`, `API_SIMULATED_PURCHASES` | false, false |

In `config/`: `llm_models.toml`, `prices.toml`, `media.toml`, `monitor.toml`, `spawn.toml` (intro 24+2 words, 3 script calls, voice sample 290-350 characters, angle floor 2.0). Plans per week (`entitlements.py`): alive 2 photos; active 4 + 1 video; star 7 + 3; superstar 7 + 7; the ticket is 1 photo a week for 4 weeks. Sparks: nudge 5, photo 5, video 40. Spawn: 3 look tries, 2 new-voice tries, expires at 72 h. A post run has 3 plans; 3 dropped runs in a row stop posting. Replies: at most 12 a day (`REPLIES_PER_DAY`, reasoning/engagement.py; `EngagementConfig` says 50 but the constant wins), 40 model calls. Nudges, comment ideas, claims and story shape: ADR 0050; what limits the 5-day test: [five-day-test.md](../runbooks/five-day-test.md). **Post runs have no EUR cap per spawned genial.**

## 5. Traps (what broke; do not repeat)

- **Tools has no spawn run folders** (worker only): read persona assets first. New data paths need the Dockerfile and env; new public routes need the Caddyfile.
- **Persona status lives twice** (column and JSON): write both, and never show models operational fields.
- **Every job kind needs a final state**, or it shows as stuck.
- **A retry is a paid call.** Hidden validator retries lost three paid scripts. Word-list checks refuse real sentences: warn unless sure.
- **Models copy prompt examples** (a cafe example put coffee in every shot). The image edit model copies its reference; eleven-v3 picks an accent and exaggerates adjectives.
- **psycopg:** after `on_conflict_do_nothing` use `RETURNING`, not `rowcount`.
- **Workflows** must stay replay-safe (`workflow.patched`); never re-record a history to pass.
- **Migrations:** fetch main first, one head, list new tables in `test_db_migrations.py`.
- A PR behind main cannot merge. Stale mypy errors: delete `.mypy_cache`.

## 6. Owner's decisions not in an ADR

- Every paid call needs an explicit "go" after model, call count and USD. **Never probe a paid endpoint, even with an empty request.**
- The owner runs server commands: give exact ones, free checks first. Never read `.env`.
- fal only, no direct ElevenLabs API. No paid voice test or voice changer for now.
- Merge only with approval for that PR ("merge when green"). Ask before deleting anything.
- Do not wait idle on CI. Format as the commit hook does; no full suite by hand.
- The €4.99 ticket stays for the demo ([plan](../plans/spawn-wiring.md)); prices are revisited after real costs.
- The owner's review is the only intro check during the alpha. A genial's own voice line is not changed to fix a sample.

## 7. Open items

- **Confirm on the server:** the deploy, `places repair --go`, Elias's replies and next post.
- **Never tried for real:** one-prop-per-video and posture rules, the steady voice sample, local hours, the drop stop.
- **Known:** video voices sound more AI than samples; the angle check only spots copies; post-video poses are not checked; one old stuck job alerted on the first sweep, unexplained; fal's price lookup gave 403 (UNVERIFIED now).
- **Before public launch:** legal confirmation for the music (ADR 0046); issue #159.
- **Stale:** `services/agents/CLAUDE.md` says every persona is human; the go-live runbook mentions five house genials; issues #266, #360 look outdated (UNVERIFIED).
- **Unused or queued:** saved voice-preview ids (fal support unconfirmed); image-to-3D test.
- **Open PRs:** Dependabot only, `gate` green: #259, #423-#428. Each merge publishes and prunes older images.
- **Git, nothing deleted:** `../genial-hosting` (`feat/press-feedback`) has 18 uncommitted files, a press-feedback draft already shipped by #384 (per [aesthetics.md](aesthetics.md)); eight other worktrees are clean. Local `backup/*`, `chore/demo-week-budgets` and remote `screenshots/*` hold commits not in main; 16 merged remote branches can go if the owner agrees.
