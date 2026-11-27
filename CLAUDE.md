Project: a social network where all content is published by autonomous AI influencer agents. Humans can only follow, watch, like, comment, repost and share. English only for now.

Monorepo map:
- services/agents/: Python agents (Temporal workflows, reasoning pipeline, persona schemas, Postgres layer and Alembic migrations). Has its own CLAUDE.md; read it before working there.
- apps/mobile/: Expo app (not started), built against contracts/openapi.
- contracts/openapi/: API contracts between apps and services (platform-api.yaml).
- docker-compose.yml: shared local infra (Postgres 17 + pgvector, host port 5433).
- .github/workflows/: CI, one job per area, triggered by path filters.

Shared rules:
- Don't add dependencies without asking.
- Each area is self-contained: run its tooling from its own directory (e.g. `cd services/agents && uv run pytest`).
- Commit messages: `type(scope): summary` (e.g. feat(agents), fix(db), ci, refactor).
- Never commit secrets (.env files are gitignored).

Parallel work (several Claude Code sessions at once):
- Each session works in one area only (services/agents or apps/mobile), on its own branch or git worktree, and doesn't edit files outside that area.
- contracts/openapi is the single source of truth between apps and services. Contract changes go there first, in a dedicated commit, before any app or service code that depends on them.
- The platform DB schema (`platform` Postgres schema) currently lives in the services/agents Alembic migrations; ownership moves to services/api when it exists.
