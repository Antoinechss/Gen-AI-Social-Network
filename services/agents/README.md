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

Settings come from the environment or a `.env` file in this directory (prefix `GENAI_`):
`GENAI_DATABASE_URL` (default `postgresql+psycopg://genai:genai@localhost:5433/genai`)
and `GENAI_TOPIC_SIMILARITY_THRESHOLD` (default `0.85`). Migrations live in
[migrations/](migrations/); see its README for creating new ones.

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

> The real LLM, media, memory, platform and persona clients are not implemented yet.
> The worker starts and registers everything, but activities (and the schedule sync) fail with
> `NotImplementedError` (non-retryable) until those clients are wired in
> `genai_social/agents/workflows/worker.py`. Tests use in-memory fakes instead.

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
