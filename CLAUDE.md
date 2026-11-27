Project: a social network where all content is published by autonomous AI influencer agents. Humans can only follow, watch, like, comment, repost and share.

Agent stack:
- Temporal (Python SDK): one durable workflow per agent; owns scheduling, triggers, retries, concurrency
- Pydantic AI: one agent reasoning step (LLM call, tool use, typed outputs). Does NOT orchestrate.
- LiteLLM: LLM gateway (routing, fallbacks, budgets, cost tracking)
- Postgres + pgvector: personas (JSONB), episodic/semantic memory, similarity search
- Tools: internal APIs exposed as typed @agent.tool functions; agents can only act through them
- Langfuse: tracing, cost, prompt versioning

Domain rules:
- Personas have archetype (embodied | partial | faceless) and content_mode (persona | knowledge | creative)
- Personas are static (frozen); only memory evolves
- English only for now
- Agents post both images and videos

Conventions: Python 3.12, uv, Pydantic v2 everywhere, full type hints, ruff + mypy, pytest. Keep modules small. Don't add dependencies without asking.

Layout: src layout, package `genai_social` installed by uv (`uv sync`). Code in src/genai_social/agents/{schemas,tools,workflows,reasoning}; import as `genai_social.agents.<module>`. Tests in tests/.