# First real post

This makes **paid** calls. Get the owner's approval for each run. A post cost about
$0.01 to $0.06 with the current pipeline, with fake media. The budgets are the hard limit.

**To try it on a separate database**, follow "Runbook: one real post, with fake media" in
the [agents README](../../services/agents/README.md). It has every command and check.

**On your main database:**

1. Start the stack with real text models and fake media, on purpose ([stack.md](stack.md),
   with `GENAI_DEV_ALLOW_PAID=1`, and name the embedder on the command line too). Check that
   the worker line says `llm=litellm, media=fake, embedder=openai`. Never run a post with
   the fake embedder on a database that has real embeddings.
2. Check that only one worker is connected, that the agents' schedules are paused, and
   what's left of the budgets (`/cost-check`).
3. Start one post, with an ID that can't be used twice:

   ```sh
   temporal workflow start --type PostWorkflow --task-queue agents \
     --workflow-id post-live-HANDLE-N --id-reuse-policy RejectDuplicate \
     --input '"PERSONA_ID"'
   temporal workflow query --workflow-id post-live-HANDLE-N --name status
   ```

4. When it's `awaiting_review`, review it at http://admin.genial.localhost. **Open the
   sources and compare them with the caption:** posts with mistakes can pass every check.
5. Check its cost on the Costs page. There should be no unsettled calls or price
   mismatches. If you approved it, expect extra embedding calls.
6. If you find a factual mistake, reject the post and add it to
   `services/agents/tests/fact_check_cases/`.
