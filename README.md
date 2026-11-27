# Gen-AI-Social-Network
## Running the agent workflows locally

Agents run as [Temporal](https://temporal.io) workflows. You need the Temporal CLI
(`brew install temporal`) and [uv](https://docs.astral.sh/uv/).

1. Start a local Temporal dev server (UI at http://localhost:8233):

   ```sh
   temporal server start-dev
   ```

2. In another terminal, install dependencies and start the worker. It polls the
   `agents` task queue:

   ```sh
   uv sync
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
uv run pytest
uv run ruff check src tests scripts && uv run ruff format --check src tests scripts
uv run mypy src tests scripts
```
