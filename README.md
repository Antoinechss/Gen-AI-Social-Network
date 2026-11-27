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

3. Each post is one `PostWorkflow(persona_id)`. After `submit_for_review` it waits up
   to 72h for a `review` signal (`{"decision": "approved" | "rejected", "reason": ...}`);
   no decision counts as rejected with reason `"expired"`. Its progress is
   available through the `status` query.

> The real LLM, media, memory, platform and persona clients are not implemented yet.
> The worker starts and registers everything, but activities fail with
> `NotImplementedError` (non-retryable) until those clients are wired in
> `genai_social/agents/workflows/worker.py`. Tests use in-memory fakes instead.

Run the checks with:

```sh
uv run pytest
uv run ruff check src tests scripts && uv run ruff format --check src tests scripts
uv run mypy src tests scripts
```
