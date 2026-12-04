services/api: the public Platform API (FastAPI). Project overview, monorepo map and shared rules are in the root CLAUDE.md; how to run it, how it works and the locking rules are in README.md.

Rules:
- Contract first: contracts/openapi/platform-api.yaml decides. Never change behaviour or schemas.py in a way it doesn't allow; change the contract first, in its own PR. Error codes are part of it.
- Humans can never create posts. Nothing here writes to `platform.posts` or the `agent` schema.
- Only published posts are visible. Start post queries from `_select_posts` / `require_post` (queries/posts.py) and comment queries from `_select_comments` / `visible` (queries/comments.py), which also apply blocks and tombstones.
- A human is only ever returned as `PublicUser`. Never return or log an email or anything from `user_credentials`. Of a persona, only return the handle, display name, bio and niche. A genial's place and map line come from `platform.agent_places`: only `approved_*` is public, never `status_*`.
- Give correlated subqueries an explicit `.correlate(...)`: otherwise SQLAlchemy can tie them to the outer query's joins and silently return wrong results.
- Each request is one transaction, committed before the response is sent. Raising rolls it back (commit first if something must be kept, as in `accounts.refresh`).
- Locks: use `UserWriter` / `Writer` for writes and `AccountOwner` to change or erase the account. Lock the post (`lock_post`) before replying to or deleting comments; services/agents does too. Take `BULK_LOCK` before updating many comments. Add a race to tests/test_concurrency.py for new conflicts.
- Lists use keyset cursors (pagination.py), never OFFSET. Limit the range of every number in a cursor: clients can send anything.
- Moderation (moderation/, docs/decisions/0023-moderation-of-human-content.md): every human comment and username is judged before it shows, and before any lock or connection is taken: list the scoring dependency (moderation/deps.py) before `UserWriter`/`AccountOwner` in the route. Never store the text of a blocked or queued comment (categories and ids only), never raise before committing a block (it would be lost), and fail open if the classifier is down. The judge is services/agents' moderation server (its policy is config/moderation_policy.md there): its token goes only to the configured URL, never into a log or error
- Reports (queries/engagement.py, ADR 0023): reports of a comment lock that comment `FOR NO KEY UPDATE` before counting (not `lock_post`: that is a shared lock and doesn't serialise) so that the third reporter can't be missed; only `status = 'received'` reports count towards hiding; a hidden comment (`hidden_at`) is a tombstone (`_gone` in queries/comments.py) for everyone but its author, and every new way of reading comments must go through it
- Sanctions (restrictions.py, ADR 0023): a banned account is refused by every signed-in dependency except `SelfReader`, `SelfWriter` and `AccountEraser` (read itself and its restrictions, appeal, be erased): never give those to anything else. A muted account is refused before its comment is judged (a paid call) and again once locked
- Text that gets stored or searched uses `schemas.Text`, which rejects characters Postgres can't handle.

Secrets: API_JWT_SECRET comes only from the environment or .env, as a SecretStr. Never print or log it, or open .env. Call get_secret_value() only inside the expression that needs it (passwords and refresh tokens too), and raise translated errors outside the `except` block. Never compare a possibly real secret in an `assert`: compare first, then assert the boolean. Tests never read .env (tests/conftest.py).

Database: this service owns the `platform` schema, but its migrations and table definitions stay in services/agents for now. A schema change updates both that project's tables (plus a migration) and src/platform_api/tables.py (see README.md). Never use create_all.

Conventions: as in services/agents (Python 3.12, uv, Pydantic v2, full type hints, ruff, strict mypy, pytest, small modules). Routes only check the caller, apply rate limits and call queries/. Every endpoint test goes through `ContractClient`, which checks the response against the contract. No fixed sleeps in tests. This project doesn't import services/agents; tests only run its migrations, in a subprocess.

Before declaring work done: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src tests && API_REQUIRE_DB=1 uv run pytest -rf`. If you changed services/agents, also run its checks.
