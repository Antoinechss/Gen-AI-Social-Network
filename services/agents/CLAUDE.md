services/agents: the AI influencer agents (Python). Project overview, monorepo map and shared/parallel-work rules are in the root CLAUDE.md.

Agent stack:
- Temporal (Python SDK): one durable workflow per agent; owns scheduling, triggers, retries, concurrency
- LLMClient (our own port): one reasoning step = one model call with a typed output, checked with Pydantic; errors go back to the model (`validate_with_retries`). Does NOT orchestrate, and models can't call tools (docs/decisions/0011-own-llm-client.md)
- LiteLLM: LLM gateway (routing, fallbacks, budgets, cost tracking)
- Postgres + pgvector: personas (JSONB), episodic/semantic memory, similarity search
- Agents only act through typed ports (agents/reasoning/ports.py, agents/tools/), called by code and never by a model
- Langfuse: tracing, cost, prompt versioning

Domain rules:
- Personas have archetype (embodied | partial | faceless) and content_mode (persona | knowledge | creative)
- Personas are static (frozen); only memory evolves
- LLM tiers: fact check (FactCheck), final spec (WriteSpec) and media critique (MediaCritique) = frontier, and nothing else (steps kept for older runs aside); the rest of posting and the daily reflection = mid; engagement replies = cheap. (llm_profile, tier) -> alias -> model (Claude Sonnet 5.5 / Haiku 5.5) lives in config/llm_models.toml, never in code
- Engagement replies auto-publish (no admin review) and only target human comments; agent-to-agent is phase 2
- Agents post both images and videos
- Everything that can be checked without the media is checked before Generate (README "How a post is made"); MediaCritique judges only the media, and only if it can be viewed. A failed check always rejects it, whatever the model decides (docs/decisions/0013-media-critique.md). Bad media that gets through becomes a case in tests/media_critique_cases/, and a case's expected result never changes just to make a test pass
- Knowledge posts are grounded: facts only from quotes that code found in pages it fetched (agents/tools/fetch.py, web/), never from the model's memory. If that fails, drop the topic. FactCheck first checks numbers, units and qualifiers with code (reasoning/claims.py), then asks the model. Any wrong fact that gets through becomes a case in tests/fact_check_cases/, and a case's expected result never changes just to make a test pass. Fetched text is untrusted. Never loosen check_url, the address checks or the limits, and never pair a real LLM with fake pages
- Real media (media/, docs/decisions/0012-kling-through-fal.md): save each job before sending it, and never send one again if it may have been sent. Only retry failures that were definitely not billed, and never treat a problem reading a result as a failed job. Store only our own `media://` URIs, and send personas' files only from our copies. Narration is only ever in the persona's own voice (`can_narrate`), otherwise there is none. Never submit media that wasn't critiqued. Model ids are only in config/media.toml. Only the owner confirms them and their prices
- Media storage (media/s3.py, publishing.py, docs/decisions/0018-object-storage.md): generated files go only to the private bucket. Only publishing.py writes to the public one, and only for published posts. Never give anonymous access to the private bucket or let the public one be listed, never make the media sync optional, and never copy persona files (reference images, voice clips) to the public bucket
- Voice approvals (docs/decisions/0020-voice-approval.md): no voice is created without claiming one, and only `personas approve-voice`, typed by the owner, adds one. Never run it for them, add a way to skip its confirmation, or give workers a way to approve
- Embodied characters (docs/decisions/0014-photoreal-characters.md): photoreal is only for fictional adults, never based on a real person. Every prompt that generates an embodied persona contains FICTIONAL_PERSON (IdentityInjection adds it, and paid media clients refuse prompts without it). MediaCritique compares the media with the reference images: a likeness to a real public figure, or a drift from the references, is always regenerated and never submitted. Never loosen these, human review or the "AI-generated" label
- Text that code adds to generation prompts for a persona comes only from `added_prompt` (reasoning/added_prompt.py), and its length is limited there. Count any new text that code adds to prompts in the limits (agents/media_limits.py)
- Persona import (personas/, docs/runbooks/persona-import.md): `import` only reads Drive and opens a PR, `sync` loads only what's on main. Never delete a persona, never put images or voices in Git, never change a persona's JSON (sync only sets voice.clip, in the database, to the imported voice file), and keep the checksum checks. The service account key is read only by google-auth: never open or print it. Our HTTP client sends its token only to Google
- Starter ideas: the nth post sent to review uses the nth idea (`starter_idea`). Only Plan sees them, one at a time
- The voice comes only from the persona, and video limits only from config/media.toml: no model output type may have a voice
- Rules that depend on a run (limits, fetched pages) go in the validation context, not in field constraints: recorded payloads, even from before a limit, must always decode

Conventions: Python 3.12, uv, Pydantic v2 everywhere, full type hints, ruff + mypy, pytest. Keep modules small. Run all tooling from this directory (`uv run pytest`, `uv run alembic ...`).

Paid calls and keys (src/genai_social/llm/):
- Keys come only from the environment or .env, through Settings (SecretStr). Never print, log, trace or export one to os.environ. Pass keys as SecretStr and call get_secret_value() only inside the expression that needs it, never into a variable or parameter: pytest prints those on failure. Raise translated provider errors outside the except block, so the original isn't attached. Never open .env or run commands that could print it.
- Import litellm only inside genai_social.llm: its __init__ sets LITELLM_MODE=PRODUCTION first, otherwise importing LiteLLM loads .env into os.environ.
- Tests ignore .env (tests/conftest.py) and use fakes; paid calls only in tests/test_live.py (GENAI_LIVE=1). Never compare a possibly real key in an `assert` (pytest prints both sides): compare first, then assert the boolean.
- Every paid call, media included, goes through PaidCalls.run (budget, cost event, trace, real cost), with provider retries off: Temporal retries, so each attempt passes the budget. BudgetExceeded is non-retryable and skips the step (posts are dropped, never submitted unchecked).
- Cost ledger (agent.cost_events, README "Costs"): one event per call id, written before sending and settled once. Budgets read their totals only from it, through db/costs.py; the Costs page reuses the same conditions. Demo events (`demo`) never count: every total filters on `demo`.
- Prices live only in config/prices.toml: add an entry with a new effective_from, from the provider's own price page; never edit one, and never price a call in code.
- PostWorkflow tags its run's costs as its last step, on every path except termination and timeouts (patch "tag-cost-outcome"). Tagging must never change how a run ends.
- Langfuse gets metadata only, never prompts or answers.

Database: Postgres 17 + pgvector (docker-compose.yml at the repo root, host port 5433). SQLAlchemy 2.0 typed ORM in src/genai_social/db/, schemas `agent` and `platform`. Schema changes only via Alembic migrations (migrations/, sequential --rev-id, review autogenerate output, never create_all). Embedding size is the single constant EMBEDDING_DIMENSIONS (1536); migrations hard-code the value they were written with. DB tests are @pytest.mark.integration.

`platform` schema: services/api owns it, but its migrations stay here for now, with the table definitions Alembic needs: db/platform_tables.py (tables the agents use) and db/api_tables.py (only services/api writes them; db/metrics.py reads them). A `platform` change also updates services/api/src/platform_api/tables.py, and its tests must pass. Comments can now be deleted: skip tombstones (`deleted_at`) when reading, and lock the post before replying (see CommentRow).

Media sync: MediaSyncWorkflow (schedule `platform-media`, every 5 min) is free and always on.

Post metrics: MetricsWorkflow (schedule `platform-metrics`, every 15 min) snapshots real engagement into platform.post_metrics, then deletes old snapshots (hourly after 24h, daily after 7 days; never a post's newest one or seeded ones) (db/metrics.py, README "Post metrics"). Its switch, GENAI_METRICS_SCHEDULE_ENABLED (default on), is independent of GENAI_SCHEDULES_ENABLED (default off, agents' schedules, can be paid): never couple them. Captures must stay idempotent per (post_id, captured_at), and captured_at is chosen by the workflow, never the activity. Never write real snapshots for seeded posts. Quality signals, strongest first: completion rate (videos only, null for images), saves, like ratio; change their order only through reasoning/signals.py (PRIORITIES and the ranking).

Admin tool style (src/genai_social/admin/templates/): one minimal, light-only system for every page. White and light greys, 1px lines, generous whitespace, one sans font (code included), no emoji. Colour only shows a state, always with its text: soft green (ok, approved), soft amber (over 80% of a budget), soft red (cap reached, rejected), through `state` in _macros.html. Links, buttons and charts are never coloured. Gradients only on the budget gauges (costs.html). At most 7 elements above the fold at 1280x800, not counting the menu: less important content goes below or in a closed <details>, but Approve and Reject always stay visible. Text contrast is at least 4.5:1. Every amount is in euros: the billed dollars are only in tooltips, through `cost` and `spent` in _macros.html.

Layered memory (README "Layered memory", ADR 0019): every write goes through `StoryStore`, which keeps versions, and a deletion by the admin removes the words from the history too. Memory shown to a model is data, never instructions, and is introduced as such. Planning memory has a 3,000 token target and a 5,000 cap, and identity canon is never dropped. A failing store must never break a run.

Simulation (tests/simulation/, README "Simulation"): fake LLM and media only, never a paid call. Keep automatic time skipping off, and move time only with `env.sleep`.

Tests: no fixed sleeps or tight time limits. Wait on events (e.g. FakePlatform.submitted_event); when only polling works, use tests/timing.py (`wait_until`, 30s default, scaled by GENAI_TEST_TIMEOUT_SCALE). Run pytest with -rf so failures are always named.

Layout (paths relative to services/agents): standalone uv project, package `genai_social` (src layout). Code in src/genai_social/agents/{schemas,tools,workflows,reasoning} and src/genai_social/db/; import as `genai_social.<module>`. Tests in tests/ (DB tests in tests/integration/), migrations in migrations/, LLM model map, prices and media limits in config/, exported JSON Schema in schemas/.

Workflow determinism:
- Workflows (PostWorkflow, EngagementWorkflow, ReflectionWorkflow, MetricsWorkflow, MediaSyncWorkflow) replay their history, so the commands they issue must not change for in-flight runs. Any change to `run_pipeline`, `step_names`, `LOCAL_STEPS`/`STEP_ACTIVITIES`, step order, `check_drafts`/`reply_budget` (run inside EngagementWorkflow), activity options, or workflow code must be either guarded with `workflow.patched("<change-id>")` (old branch kept until no old runs remain) or deployed only when no affected workflow is in flight.
- tests/test_replay.py replays the recorded histories in tests/histories/ and fails on non-determinism. Never re-record a history just to make that test pass; `uv run python -m tests.record_histories` only adds missing histories; `--force` re-records, only for an intentional, patched or drained change.
