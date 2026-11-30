# Database migrations

Both schemas are migrated from `services/agents`
([ADR 0005](../decisions/0005-shared-postgres.md)).

## Apply

1. Stop the stack ([stack.md](stack.md)), then pull the new code.
2. Start only Postgres, and migrate:

   ```sh
   docker compose up -d --wait postgres
   cd services/agents
   uv run alembic current        # before
   uv run alembic upgrade head
   uv run alembic current        # must end with (head)
   ```

3. Start the stack again. `dev-up.sh` refuses to start if a migration is missing.

There's no automatic backup. Before a migration that changes or deletes data, make one
outside the repo. It contains private data:

```sh
(umask 077; docker compose exec -T postgres pg_dump -U genai -Fc genai > ~/genai-backup.dump)
```

Going back (`uv run alembic downgrade -1`) can lose data. Read the migration's `downgrade`
first.

## Write

1. Change the table definitions in `services/agents/src/genai_social/db/`. For `platform`,
   also update `services/api/src/platform_api/tables.py`.
2. Generate it against an empty, migrated scratch database, **never your real one**, with
   `GENAI_ENV_FILE=/dev/null` and an explicit `GENAI_DATABASE_URL`:
   `uv run alembic revision --autogenerate --rev-id NNNN -m "..."`.
3. Read it. Autogenerate misses some changes, such as check constraints added to an
   existing table: add them by hand.
4. Run both the agents and API tests.
