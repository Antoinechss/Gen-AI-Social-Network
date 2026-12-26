# 0049: Every paid job is watched, and failures are told to the owner's phone

- **Status:** Accepted (the owner's request of 2026-12-16); amended 2026-12-26 (the owner's request
  during the lab): a post or an intro entering the review queue is told too, at the default
  priority (`review`, docs/runbooks/alerts.md)
- **Date:** 2026-12-16

## Context

Elias's spawn failed in the middle of paid work and the owner learned it by looking. A paid job (Kling, an
image, a voice, a music track) can fail, or hang, and what it cost is real money. The admin tool shows costs, not
jobs, and nothing says "look now".

## Decision

- **A Generation page** in the admin tool (`/generation`, refreshing every 10 s) lists every paid job of the last 7
  days, for posts (`agent.media_jobs`) and for spawns (`platform.spawn_jobs`): its state in plain words (queued,
  running, done, failed), what it is for (a spawn's looks, angles, voices, intro; a post's image, video, music),
  the model, its cost (the ledger's event with the job's id), how long it took, who it is for (a link to the
  genial or the Spawns page) and, for a failure, a sentence on what went wrong (`generation/jobs.py`: never the
  provider's own text, which can quote a request). Failed and stuck jobs come first, and are pinned on
  Today -> Needs a look. A job is **stuck** when it is still queued or running longer than expected for its kind
  (`config/monitor.toml`: image 4 min, video 15, voice and speech 5, music 7): numbers to tune on real timings.
- **Alerts through ntfy.sh** (`alerts/`), to the owner's phone, **once each**: a paid job that failed, a job that is
  stuck, a spawn that failed, an intro that could not be made, a post run that failed. `agent.alerts_sent` keeps
  what was told (claimed before sending, released if the send fails, so the next sweep tries again). The first sweep
  only records what had already failed (the baseline), so that turning alerts on never floods the phone; a failure
  older than 2 hours is never told; at most 5 messages per sweep, then one "N more". `GENAI_ALERTS_DIGEST=daily`
  adds one morning summary. `python -m genai_social.alerts test` sends one test message.
- **The sweep runs in the spawn dispatcher's housekeeping** (`SpawnActivities.reap`, every 10 s, at most one sweep a
  minute): no new workflow or schedule, so no change to a workflow's commands. It is always on; without
  `GENAI_NTFY_TOPIC` it does nothing.

## Privacy

ntfy.sh is a public service: **whoever knows a topic's name can read what is sent to it, and can send to it**. So:
the topic is a long random secret (`GENAI_NTFY_TOPIC`), set by hand on the server, only in the worker's and the
tools' environment (a test checks it); it is never written in a file, a test or the repository, never logged, and
never in an error. A message has only what the owner needs: what happened, to which genial (a public handle) or
spawn (its name), a short sentence on why, and the admin link. Never a prompt, a person's text, an email or a
key. The admin link is a Tailscale address (`GENAI_ADMIN_URL`): useless to anyone else. If the topic leaks,
change it (the old one goes quiet). A self-hosted ntfy server would remove the public service: `GENAI_NTFY_SERVER`.

## Consequences

- A worker restart does not repeat an alert (the table), and a long outage of ntfy.sh loses nothing within the
  2-hour lookback.
- A job that fails and a spawn that fails because of it are two alerts (two things to look at).
- The post run failures are the Costs page's (cost events with the outcome `failed`): a run that failed before any
  paid call is not seen, as on the Today page.
- Not covered: LLM calls on their own (they are in the ledger and the traces, not in the job tables) and voice
  designs (kept in the spawn's folder). They show up as a failed run or a failed spawn.
