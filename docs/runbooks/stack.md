# Start and stop the stack

The first time, follow "Running everything locally" in the [README](../../README.md).

**Start:** `scripts/dev-up.sh`. It uses the settings in `services/agents/.env`. To use real
text models with fake media, and leave the agents' schedules off, for this run only:

```sh
GENAI_LLM_BACKEND=litellm GENAI_EMBEDDER_BACKEND=openai GENAI_MEDIA_BACKEND=fake \
  GENAI_SCHEDULES_ENABLED=false scripts/dev-up.sh
```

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
