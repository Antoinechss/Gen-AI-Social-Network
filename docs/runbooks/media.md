# Real media

How it works, and why: [ADR 0012](../decisions/0012-kling-through-fal.md). Everything here
is **paid**: get the owner's approval first.

## Turn it on

1. **Confirm the models and prices** on the provider's own pages. fal's were accepted on
   2026-12-01; Replicate's still need this. Model ids are in
   `services/agents/config/media.toml`. In `config/prices.toml`, add one entry per model:
   `seconds` **and** `audio_seconds` for video models, `images` for image models, and
   `requests` for the voice model. Then update
   `test_only_providers_the_owner_confirmed_have_real_prices`.
2. Install ffmpeg (`brew install ffmpeg`), and apply the migrations
   ([migrations.md](migrations.md)).
3. Add the key (`FAL_KEY` or `REPLICATE_API_TOKEN`) to the agents' settings file. Use a key
   with a spending limit if the provider allows it.
4. **Run the live test**, from `services/agents`. It makes one image and one 5-second video,
   can spend at most EUR 0.99, and prints the files, costs and critiques:

   ```sh
   GENAI_LIVE=1 uv run pytest -rf -s -m live -k real_media
   ```

   Look at both files. They're kept in `services/agents/.media/`. These costs aren't in our
   ledger. If it fails, **check the provider's dashboard before running it again**: it
   doesn't save its jobs, so running it again makes and pays for new ones.
5. Get each persona's files under `services/agents/assets/personas/<handle>/` with
   [`personas sync`](persona-import.md): its reference images and, to narrate with a
   character, its voice clip (mp3 or wav, 5-30 seconds, a single clean voice that we have the
   right to use).
6. **Approve each voice** that may be created (see below). Without approval, that persona's
   videos have no narration.
7. Start the stack with `GENAI_MEDIA_BACKEND=fal` and `GENAI_LLM_BACKEND=litellm`.

**Check the budgets.** A video must fit what's left of the persona's daily budget, the
overall daily cap and the weekly media cap. At fal's listed price, 8
seconds with sound costs about $0.90. That's almost all of a EUR 1 persona budget, so a
second attempt on the same day is refused and the post is dropped. The first video is still
paid for. 15 seconds (about $1.68) doesn't fit at all.

## "A job may have been sent"

We don't know whether the provider got the job, so it's never sent again. The post failed,
and the job's worst case still counts in the budgets. The error gives its call id:

```sh
docker compose exec postgres psql -U genai -d genai -c \
  "SELECT call_id, provider, model, status, started_at, error FROM agent.media_jobs
   WHERE status IN ('sending', 'sent') ORDER BY started_at DESC LIMIT 10"
```

Look for a job sent at that time on the provider's dashboard, and note what it cost. Don't
change `media_jobs` or `cost_events` to make it retry: start a new post instead. It's a new
paid job.

## Failed and moderated jobs

They stay in `agent.media_jobs` with their error. Each one's cost is in `agent.cost_events`,
where `id` is the job's `call_id`:

- **Server errors:** free, and retried as new jobs.
- **Rejected or moderated:** never retried. They cost what the provider says, or their worst
  case if it doesn't say (shown as unsettled on the Costs page).
- **Over 40 minutes:** cancelled. They may still be billed, so their worst case counts.

## Approve a voice

Creating a persona's voice is paid, and needs your approval
([ADR 0020](../decisions/0020-voice-approval.md)). After `personas sync`, with the database
running, from `services/agents`, in your own terminal:
```sh
uv run personas approve-voice <handle> --by "Your name"   # shows the price, asks you to type the handle
uv run personas voices                                    # who approved what, and when
```
The voice is then created with the persona's next narrated video. An approval is for the
clip as it is now and for one paid job. After a new clip, or a failed job that may have been
billed, approve again.

## A voice stopped working

Provider voice ids are only a cache. Delete the persona's row from `agent.media_voices`. The
next narrated video makes the voice again from our clip (paid), once you've approved it
again. Replacing the clip does the same. To find its row, run `shasum -a 256` on the clip and look for that `clip_sha256`.

## Files

Generated files are in `services/agents/.media/` (or `GENAI_MEDIA_DIR`), which isn't in Git.
The API reads them from there (`API_MEDIA_DIR`) to show published posts. If a post shows a
placeholder instead, the API's log says why (`.dev-logs/api.log`).
**Back it up:** posts only store our URI, and providers delete their copies. A post's media
is lost if its file is. Files of failed and rejected posts are kept too: nothing deletes
them yet.
