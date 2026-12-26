# Alerts to your phone, and the Generation page

What watches the paid jobs, what tells you, and how to set it up. Why and what is told: [ADR 0049](../decisions/0049-generation-monitor-and-alerts.md).

## Set it up (once)

1. **Pick a topic**: a long random word, e.g. `openssl rand -hex 16`, prefixed with something you recognise
   (`genials-3f9c...`). Anyone who knows it can read what is sent to it (ntfy.sh is public): never share it, never
   put it in a file in git, a chat or a screenshot.
2. **On your phone**: install the ntfy app and subscribe to that topic (server: ntfy.sh).
3. **On the server**, in the settings file (`/opt/genial/.env`, by hand):

   ```sh
   GENAI_NTFY_TOPIC=<your topic>
   GENAI_ADMIN_URL=http://<the server's Tailscale address>:8400      # where the alert's link goes
   GENAI_ALERTS_DIGEST=daily                                          # optional: a summary each morning (UTC)
   GENAI_ALERTS_REVIEW_URL=http://<Tailscale address>:8400/<review page>  # optional: what a review alert opens
   GENAI_ALERTS_REVIEW=false                                          # optional: no review alerts (on by default)
   ```

   Then deploy (or `./compose.sh up -d worker`): the worker reads them at start.
4. **Test it** (free, sends one message):

   ```sh
   cd /opt/genial/live/scripts/alpha
   ./compose.sh run --rm tools python -m genai_social.alerts status    # set / NOT set, never the topic
   ./compose.sh run --rm tools python -m genai_social.alerts test      # "Genials: test alert" on your phone
   ```

The first sweep after the worker starts only notes what had already failed: you are not sent old news.

## What you get

| Message | What to do |
| --- | --- |
| **Failed: <what>** (a paid job failed) | The Generation page says which, for whom, and why in a sentence. A `403` is a key that can't use the model; a safety filter is a prompt to change. |
| **Stuck: <what>** (queued or running longer than expected) | Wait a few minutes, then look at the provider's dashboard; a stuck job is never sent again by itself. |
| **A spawn failed** | Its ticket is refunded. The Spawns page has the reason. |
| **An intro could not be made** | The genial waits without an intro: `python -m genai_social.spawn.redo_intro <id>` (spawn-go-live.md). |
| **A post failed** | The Costs page, and the genial's page. |
| **To review: @handle** (`photo`, `video` or `intro` · N waiting in total), at the default priority | A post or an intro entered the review queue: the admin's review page (its link, with `GENAI_ALERTS_REVIEW_URL`). Never its caption or prompt. The daily summary also says how many wait. |
| **N more alert(s)** | A flood: five are sent, the rest are summed up. Look at the Generation page. |

At most one message per failure. A message that could not be delivered is tried again a minute later.

## The Generation page

The admin tool's **Generation** (over Tailscale): every paid job of the last 7 days, refreshing every 10 seconds. **Needs a
look** comes first (stuck, then failed), then **Running now**, then the latest. Failed and stuck jobs are also on
**Today -> Needs a look**. How long a job may take before it is "stuck" is in `config/monitor.toml` (`expected_s`).

## If the topic leaks

Change `GENAI_NTFY_TOPIC` (a new random one), subscribe to it on your phone, redeploy. The old one goes quiet.
