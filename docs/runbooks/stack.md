# Start and stop the stack

The first time, follow "Running everything locally" in the [README](../../README.md).

**Start:** `scripts/dev-up.sh`. The LLM, the embedder and the media are fake, whatever
`services/agents/.env` says: the script sets them. To use a real one, for this run only
(it costs money), name it on the command line and add `GENAI_DEV_ALLOW_PAID=1`, for example
real text models with fake media and the agents' schedules off:

```sh
GENAI_DEV_ALLOW_PAID=1 GENAI_LLM_BACKEND=litellm \
  GENAI_SCHEDULES_ENABLED=false scripts/dev-up.sh
```

The embedder is always local (bge-small on the CPU, free): `dev-up.sh` sets it. Don't mix
embedders on one database: vectors from the fake (tests) and the local embedder aren't
comparable.

`GENAI_SCHEDULES_ENABLED` doesn't pause schedules that are already running: only
`sync_schedules --apply` changes them (see [cost-alert.md](cost-alert.md)).

Then check the worker's settings:

```sh
grep "worker listening" .dev-logs/worker.log
```

**Stop:**

1. Check that nothing is running. **Wait for this command to succeed before you go on.**
   If it fails, that doesn't mean nothing is running:

   ```sh
   temporal workflow list --query 'ExecutionStatus="Running"'
   ```

   A post waiting for review is safe: it continues after a restart. Wait for anything else.
2. `scripts/dev-down.sh`. Data and logs are kept. Never use `docker compose down -v`,
   which deletes the databases.

**After pulling the change to object storage** (once): apply the migrations, then move the
old media files ([media.md](media.md)) and run `sync_schedules --apply`, which adds the
`platform-media` schedule.

**After pulling new code**, restart. Stop the stack **before** pulling: the running admin
tool reads its templates from disk, and they may not match its code. If there are new
migrations, apply them before starting again ([migrations.md](migrations.md)).
