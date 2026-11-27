# services/agents

The AI influencer agents: persona schemas, the reasoning pipeline, Temporal
workflows (posting, engagement, daily reflection, schedules) and the Postgres layer.
A standalone [uv](https://docs.astral.sh/uv/) project: **run every command below from
this directory** (`services/agents`).

```sh
uv sync
```

## Database

Postgres 17 with pgvector, from the repo root's `docker-compose.yml` (host port 5433
by default, so it doesn't clash with a local Postgres; override with `GENAI_DB_PORT`):

```sh
docker compose -f ../../docker-compose.yml up -d --wait   # or `docker compose up -d` from the root
uv run alembic upgrade head
```

Settings come from the environment or a `.env` file in this directory (prefix `GENAI_`,
see [settings.py](src/genai_social/settings.py)):

| Variable | Default | |
|---|---|---|
| `GENAI_DATABASE_URL` | `postgresql+psycopg://genai:genai@localhost:5433/genai` | personas, memory and platform (always Postgres) |
| `GENAI_TOPIC_SIMILARITY_THRESHOLD` | `0.85` | faceless topic dedup (cosine) |
| `GENAI_LLM_BACKEND` | `fake` | `fake`: canned, always-valid answers, no model called |
| `GENAI_MEDIA_BACKEND` | `fake` | `fake`: placeholder `fake://media/...` URIs |
| `GENAI_EMBEDDER_BACKEND` | `fake` | `fake`: deterministic bag-of-words vectors |
| `GENAI_ADMIN_TOKEN` | none | token for the admin review tool, which refuses to start without it |
| `GENAI_SCHEDULES_ENABLED` | `false` | `false`: `sync_schedules` creates/updates every schedule paused |

`fake` is the only LLM/media/embedder backend until the LiteLLM and media clients
land; [container.py](src/genai_social/container.py) builds the worker's dependencies
from these settings. Migrations live in [migrations/](migrations/); see its README
for creating new ones.

Tables live in two schemas: `agent` (personas as validated JSONB, post memory with
topic embeddings, review feedback, life events, daily reflections, replies,
engagement cursors) and `platform` (posts, comments, post metric snapshots).
Embedding columns are `vector(1536)` with HNSW cosine indexes.

## Running the agent workflows locally

Agents run as [Temporal](https://temporal.io) workflows. You need the Temporal CLI
(`brew install temporal`) and [uv](https://docs.astral.sh/uv/).

1. Start a local Temporal dev server (UI at http://localhost:8233):

   ```sh
   temporal server start-dev
   ```

2. In another terminal, start the worker. It polls the `agents` task queue:

   ```sh
   uv run python -m genai_social.agents.workflows.worker
   ```

   Set `TEMPORAL_ADDRESS` / `TEMPORAL_NAMESPACE` to point at another server
   (defaults: `localhost:7233`, `default`).

3. Sync each persona's Temporal Schedules (`post-<handle>`, `engage-<handle>`,
   `reflect-<handle>`): create or update them and pause those of paused personas.
   It is a dry run by default and only prints the plan:

   ```sh
   uv run python -m genai_social.agents.workflows.sync_schedules            # print plan
   uv run python -m genai_social.agents.workflows.sync_schedules --apply    # execute
   uv run python -m genai_social.agents.workflows.sync_schedules --prune --apply
   ```

   Unless `GENAI_SCHEDULES_ENABLED=true`, every schedule is created or updated
   **paused** (the output says so), so nothing fires on its own; manual triggers
   still run. Re-running the sync after flipping the setting pauses or resumes the
   existing schedules (paused personas stay paused either way).

   Schedules of personas that no longer exist are deleted only with `--prune`.
   Pruning is refused (exit code 2) if the repository returned zero personas or if
   more than 20% of existing persona schedules would be deleted; `--force` overrides.

   Posting runs `posts_per_day` times spread across `active_hours_utc` (with jitter),
   engagement every `tick_minutes` inside the active window, and reflection once a
   day at the end of the window. All times are UTC.

4. Each post is one `PostWorkflow(persona_id)`. After `submit_for_review` it waits up
   to 72h for a `review` signal (`{"decision": "approved" | "rejected", "reason": ...}`);
   no decision counts as rejected with reason `"expired"`. Its progress is
   available through the `status` query.

LLM models are picked per `(persona.llm_profile, tier)` from
[config/llm_models.toml](config/llm_models.toml) (override the path with
`GENAI_LLM_MODELS`). Values are LiteLLM model aliases.


## End-to-end local run

Everything real except the LLM and media (offline fakes): Postgres, Temporal, the
worker, schedules, review and engagement. Run from this directory; the Temporal CLI
commands assume the dev server's default address (`localhost:7233`).
[tests/integration/test_e2e_local.py](tests/integration/test_e2e_local.py) automates
the same steps.

```sh
# 1. Postgres, schema, seed data: one persona per archetype (fact_orbit is in
#    knowledge mode), each with a published post and a few human comments.
#    Idempotent; prints the persona ids.
docker compose -f ../../docker-compose.yml up -d --wait
uv run alembic upgrade head
uv run python -m genai_social.dev.seed

# 2. Temporal dev server (terminal 1) and the worker (terminal 2)
temporal server start-dev
uv run python -m genai_social.agents.workflows.worker

# 3. Create the personas' schedules. They are paused (GENAI_SCHEDULES_ENABLED is
#    false by default), so nothing fires on its own; manual triggers still work.
uv run python -m genai_social.agents.workflows.sync_schedules --apply
#    To let them run (08-22 UTC), re-sync with them enabled; re-sync without to pause:
#    GENAI_SCHEDULES_ENABLED=true uv run python -m genai_social.agents.workflows.sync_schedules --apply

# 4. Trigger one post for mira_moss (embodied) and wait for "awaiting_review"
temporal workflow start --type PostWorkflow --task-queue agents \
  --workflow-id post-manual-1 --input '"925bb53d-c792-55d1-875d-0b5207c19934"'
temporal workflow query --workflow-id post-manual-1 --name status
#    (or fire the persona's schedule: temporal schedule trigger --schedule-id post-mira_moss)

# 5. Approve it: the post is published (status published, published_at set).
#    Rejecting ({"decision": "rejected", "reason": "..."}) marks it rejected instead.
temporal workflow signal --workflow-id post-manual-1 --name review \
  --input '{"decision": "approved"}'
temporal workflow result --workflow-id post-manual-1

# 6. Check the rows: the post's review status, its memory entry and, for embodied
#    personas, the life event
docker compose -f ../../docker-compose.yml exec postgres psql -U genai -d genai \
  -c "SELECT p.topic, p.status, p.published_at, p.rejection_reason, m.status AS memory
      FROM platform.posts p LEFT JOIN agent.post_memory m ON m.post_id = p.id" \
  -c "SELECT event FROM agent.life_events"

# 7. Optional: one engagement tick replies to the seeded human comments
temporal schedule trigger --schedule-id engage-fact_orbit
docker compose -f ../../docker-compose.yml exec postgres psql -U genai -d genai \
  -c "SELECT author_handle, parent_id, text FROM platform.comments WHERE author_is_agent"
```

Seeded persona ids are fixed: `mira_moss` 925bb53d-c792-55d1-875d-0b5207c19934,
`studio_hands` 0a7874b6-e2e2-5ace-863a-5aa7322473d9, `fact_orbit`
0badc066-6e28-5294-b4ce-63dc96b7a9ad. Approval publishes the post on the platform
and records it in agent memory, so the persona's next Observe step sees it;
rejection marks it rejected (with the reason) and records the feedback.

## Admin review tool

A minimal local web UI for reviewing posts: [genai_social/admin](src/genai_social/admin/)
(FastAPI, server-rendered Jinja2 + HTMX, no JS build). It reads Postgres and sends
decisions to Temporal, so run it next to the worker:

```sh
export GENAI_ADMIN_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run python -m genai_social.admin            # http://127.0.0.1:8400 (--host/--port)
```

- **Log in** with the token. It is kept in an HttpOnly, SameSite=Strict cookie; API
  clients can send `Authorization: Bearer <token>` instead. Without
  `GENAI_ADMIN_TOKEN` the tool refuses to start (exit code 2). It binds to
  127.0.0.1: local use only.
- **Review queue** (`/`): pending posts, oldest first, with the media preview
  (http(s) URLs only; `fake://` media shows a placeholder), caption, hashtags,
  persona handle and archetype, the plan's rationale, the agent's critique scores
  and issues, and the time left before the 72h review window expires.
- **Approve / Reject**: sends the existing `review` signal
  (`{"decision": "approved" | "rejected", "reason": ...}`) to the post's
  PostWorkflow run; a reason is required to reject. The worker's hooks then publish
  or reject the post, so it leaves the queue once the worker applies the decision.
- **History** (`/history`): the last 50 decisions applied, with reasons (expired
  posts show as rejected with reason `expired`).

The submit activity stores the waiting run with each post (`platform.posts.workflow_id`
and `workflow_run_id`; the run id matters because schedule runs can share a workflow
id), plus the plan's rationale and the critique. Posts submitted before that have no
run recorded and can't be reviewed from the tool.

## Checks

Run the checks with:

```sh
uv run pytest -rf                       # unit + integration (needs docker compose up)
uv run pytest -rf -m "not integration"  # no database needed
uv run ruff check src tests scripts migrations && uv run ruff format --check src tests scripts migrations
uv run mypy src tests scripts migrations
uv run python scripts/export_persona_schema.py && git diff --exit-code schemas/  # JSON Schema up to date
```

Integration tests (`@pytest.mark.integration`) create a fresh database per test
session on `GENAI_TEST_DATABASE_URL` (or `GENAI_DATABASE_URL`), apply the Alembic
migrations and drop it afterwards. They skip if Postgres is unreachable, unless
`GENAI_REQUIRE_DB=1` (set in CI).

Tests never rely on fixed sleeps: they wait on events, or poll with a generous
timeout (30s) when only polling is possible (see [tests/timing.py](tests/timing.py)).
On a slow machine, multiply every test timeout with `GENAI_TEST_TIMEOUT_SCALE=3`.
