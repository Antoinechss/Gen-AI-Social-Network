# Go-live v2: voice notes and the new engine

The next server deploy, from `9bbeb79` to `main`: "Express your vision"
([ADR 0065](../decisions/0065-express-your-vision.md)) and the new story engine (ADRs
[0063](../decisions/0063-seasons-and-episodes.md), 0064, 0066 to 0069), before the 6 spawns. It
also brings nudge states, the recorded AI consent and 18+ box, the terms and privacy pages,
genials' popularity scores ([ADR 0073](../decisions/0073-popularity-score.md)), moderation
records kept a year ([ADR 0074](../decisions/0074-moderation-records-kept-a-year.md)), a person's
genials erased with their account ([ADR 0075](../decisions/0075-genials-go-with-their-owner.md)),
and an owner's pause and delete of their genial
([ADR 0076](../decisions/0076-owners-pause-their-genials.md)). Do the steps in order and stop at
the first that fails. How the server works: [alpha-hosting.md](alpha-hosting.md).

**Server** commands run as the deploy user; **Mac** ones in this repository. This repository is
public: no key, address or budget figure goes in this file, an issue or a chat.

**Never tried on the server:** voice notes, and the new engine. The engine's last changes also
have no bench score: the last round stopped unscored because the Anthropic account ran out of
credit ([engine-iterations.md](../handoff/engine-iterations.md)).

## 1. Before you start

1. **Credit.** Look at the Anthropic and fal balances. Without Anthropic credit, posts, replies,
   moderation and voice notes all fail.
2. **The release** (Mac): `git fetch && git rev-parse origin/main`. Its `publish` job must have
   passed, and it must contain these commits: the engine, voice notes and the proxy's upload
   limit for them (`bdd7b79`), nudge states (`9e57e87`), the legal pages (`8114a26`), their
   final text (`b6f5b27`) and its fixes (`0f1438b`), AI consent (`7b3c7f7`), popularity
   (`c10059e`), moderation retention (`dcf4c20`) and the erasure of genials (`60afb51`):
   `for c in bdd7b79 9e57e87 8114a26 b6f5b27 0f1438b 7b3c7f7 c10059e dcf4c20 60afb51; do git merge-base --is-ancestor $c <sha> || echo "missing $c"; done`
   prints nothing. The owner's pause and delete come with migration 0068:
   `git cat-file -e <sha>:services/agents/migrations/versions/0068_genial_pauses.py && echo ok`
   prints `ok`.
3. **Where you are** (server). Write down the current release: it is the way back.

   ```sh
   cd ~
   /opt/genial/live/scripts/alpha/deploy.sh status                      # expect 9bbeb79...
   cd /opt/genial/live/scripts/alpha
   ./compose.sh run --rm tools alembic current                          # expect 0062
   df -h /
   cd ~
   ```
4. **DNS for the legal pages** (Cloudflare, `genialsocial.app`, DNS, Add record). Add this one
   record and change no other: the `MX` and `TXT` records there carry the domain's email.

   | Type | Name | IPv4 address | Proxy status | TTL |
   |---|---|---|---|---|
   | `A` | `@` | the same address as the `api` record | **DNS only** (grey cloud) | Auto |

   No `AAAA` record. Check from the Mac: `dig +short @1.1.1.1 genialsocial.app` prints what
   `dig +short @1.1.1.1 api.genialsocial.app` prints. Add it before the deploy, so that the
   proxy gets its certificate at once.

## 2. Back up

```sh
/opt/genial/live/scripts/alpha/backup.sh
/opt/genial/live/scripts/alpha/backup.sh list          # write down the newest name
cp -p /opt/genial/.env /opt/genial/.env.before-v2      # holds secrets: delete it after a few days
```

`deploy.sh` takes another backup by itself just before it migrates. Media is in neither: the
files stay in the buckets.

## 3. Settings in `/opt/genial/.env`

Edit the file in an editor. To see which settings have a value, **names only**:

```sh
grep -E '^[A-Z0-9_]+=.' /opt/genial/.env | cut -d= -f1 | sort
grep -E '^[A-Z0-9_]+=' /opt/genial/.env | cut -d= -f1 | sort | uniq -d   # written twice: prints nothing if fine
```

### Add or change for this release

| Setting | What to do |
|---|---|
| `COMPOSE_PROFILES` | Keep what it lists, and make sure `moderation` is one of them. Voice notes run in that service |
| `MODERATION_TOKEN` | Set it if it has no value: `openssl rand -hex 32`. With voice notes on and no token, the API does not start |
| `API_MODERATION_BACKEND` | The remote backend (spawning needs it too) |
| `API_VISION_BACKEND` | **New.** Turn it to the remote backend |
| `GENAI_VISION_DAILY_CALLS` | **New, optional.** Leave it empty for the default of 50 notes a day |
| `FAL_KEY` | Already set. If the key is limited to some models on fal's site, **add `fal-ai/whisper`** to them |
| `GENAI_IDEA_EVERY` | Leave it empty: the new default is for the new engine. Remove a value set earlier |
| `LEGAL_DOMAIN` | **New.** `genialsocial.app`: the terms and privacy pages (step 1's DNS record). Without it they are not public |
| `API_POPULARITY_ENABLED` | **New, optional.** Leave it empty: the scores are on by default. `false` stops them where they are |

The new engine needs no new setting: deploying turns it on.

### Check they still have a value

| For | Settings |
|---|---|
| Models and media, real | `ANTHROPIC_API_KEY`, `FAL_KEY`, `GENAI_LLM_BACKEND`, `GENAI_MEDIA_BACKEND`, `GENAI_USD_TO_EUR` |
| Posting | `GENAI_SCHEDULES_ENABLED`, `GENAI_DAILY_BUDGET_EUR` (voice notes count in it too) |
| Email (Resend, already set) | `API_EMAIL_BACKEND`, `API_RESEND_API_KEY`, and `API_REQUIRE_CONFIRMED_EMAIL` once a code arrives ([email.md](email.md)) |
| Spawning | `GENAI_STYLE_LORA_URL`, `API_S3_ACCESS_KEY_ID`, `API_S3_SECRET_ACCESS_KEY`. `API_SPAWNS_PAUSED` must be empty or off |
| The 6 spawns | `GENAI_SPAWNED_MONTHLY_EUR`, `API_SPAWNS_PER_DAY`, `GENAI_MUSIC_ENABLED`; `API_SIMULATED_PURCHASES` off. Values: [five-day-test.md](five-day-test.md#1-the-settings-write-them-by-hand-in-optgenialenv-step-4-of-spawn-go-livemd) |

`GENAI_LLM_BACKEND` matters for the test below: with the fake backend, a voice note gets a made-up
answer and costs nothing.

## 4. Deploy

With schedules on, a genial that is due posts within about 5 minutes of the deploy, on the new
engine, and that is paid. To choose the moment yourself, pause it in the admin tool first.

```sh
cd ~
/opt/genial/live/scripts/alpha/deploy.sh <sha>
```

It backs up, migrates, restarts, syncs the schedules and checks the worker stays up.

**Six migrations.** `0063_vision_uses` adds the table `platform.vision_uses` (who sent a voice
note, and when). `0064_nudge_progress` adds three empty columns to `platform.genial_nudges`
(where a nudge has got to). `0065_ai_consent_and_age` adds the table
`platform.ai_consent_events` and the empty column `platform.users.age_confirmed_at`.
`0066_genial_scores` adds the tables `platform.genial_scores` (a score per genial and hour) and
`platform.account_devices` (which device an account signs in on, for the score's owner rule).
`0067_genial_deletions` adds `platform.genial_deletions` (genials to erase) and
`0068_genial_pauses` adds `platform.genial_pauses` (genials their owner paused); both start
empty. None changes or drops anything. The engine needs no migration of its own: each genial's story is
read as it is, and its next post writes it a first season.

No workflow code of a post changed since `9bbeb79`, so runs that wait for your review carry on.
The schedule sync creates one new platform schedule, `platform-genial-requests` (every minute,
always on): it carries out owners' pauses and erases deleted genials. No new setting.

If the deploy fails, do what its message says and go to [Roll back](#8-roll-back).

## 5. Checks (free)

```sh
cd /opt/genial/live/scripts/alpha
./deploy.sh status                              # current: <sha>
./compose.sh run --rm tools alembic current     # 0068 (head)
./compose.sh ps
./compose.sh logs --since 10m api worker moderation      # no traceback
```

`ps` must show:

| Service | State |
|---|---|
| `postgres`, `temporal`, `api`, `moderation`, `admin` | healthy |
| `caddy`, `worker`, `temporal-ui` | up, not restarting |

The keys reach the moderation service (this prints whether, never what):

```sh
./compose.sh exec moderation python -c "
from genai_social.settings import get_settings
s = get_settings()
print('llm', s.llm_backend, '; fal key', s.fal_key is not None, '; anthropic key', s.anthropic_api_key is not None)"
```

It must say `llm litellm ; fal key True ; anthropic key True`.

The proxy takes a voice note up to 2.5 MB, and 1 MB of anything else:

```sh
./compose.sh exec caddy grep -A2 '^\s*request_body' /etc/caddy/Caddyfile   # 2.5MB (voice), then 1MB
```

The terms and privacy pages ([deploy/alpha/legal](../../deploy/alpha/legal)):

```sh
for page in terms privacy; do curl -s -o /dev/null -w "$page %{http_code}\n" https://genialsocial.app/$page; done   # both 200
```

If it fails on the certificate, check the DNS record, then
`./compose.sh logs --since 10m caddy` on the server.

From your computer:

```sh
curl -s https://api.genialsocial.app/v0/config                              # "vision_enabled": true
curl -s -o /dev/null -w '%{http_code}\n' https://api.genialsocial.app/v0/me  # 401
curl -s -o /dev/null -w '%{http_code}\n' -X DELETE https://api.genialsocial.app/v0/me/ai-consent  # 401 (404: old release)
```

**Popularity:** the first scores are written about 2 minutes after the next full hour. Then the
admin tool's genial page shows a **Popularity** section (the four parts and what was left out),
and on the server `./compose.sh logs --since 2h api | grep "scored"` says `scored N genials`.
Expect low scores: only accounts with a confirmed email count (ADR 0073).

**Moderation retention:** nothing to see on the first day. The hourly sweep deletes reports and
decisions a year after the decision; bans in force stay.

Then: the admin tool opens over Tailscale, its Spawns page loads, and in the Temporal UI
`platform-spawn-dispatch`, `platform-entitled-posts` and `platform-genial-requests` are not
paused. `platform-genial-requests` runs every minute; its runs end within seconds when nobody
asked for anything. From your computer, the owner routes answer without a session:

```sh
curl -s -o /dev/null -w '%{http_code}\n' -X PUT https://api.genialsocial.app/v0/me/genials/x/pause  # 401 (404: old release)
```

## 6. Publish the app and turn spawning on

1. **App** (Mac, your call): from an up-to-date `main`, with `npm install` done in `apps/mobile`,
   `scripts/app-publish.sh "express your vision"` ([alpha-testers.md](alpha-testers.md#publish)).
   The voice button shows only when `vision_enabled` is true. Reopen the project on your phone.
   Publish only now, after the deploy: once the app sends the 18+ box
   ([the brief](../handoff/ai-consent-and-18-for-aesthetics.md)), the old server would refuse
   its sign-ups.
2. **Spawning on:** admin tool, **Spawns** page, with a reason. Do it while you watch. A voice
   note is refused while it is off.
3. **Your test account** must be a spawner with at least one genial left (admin tool, **Spawner
   codes**) and, if confirmation is required, a confirmed email. A voice note does not use up the
   genial.

## 7. The two paid tests

### 7.1 A test voice note: say "go" first

**fal `fal-ai/whisper` 1 call, Claude Haiku 5.5 1 call: about USD 0.003.**

In the app, open the spawn form, record 10 to 30 seconds describing a character, and wait (about
10 s). The fields fill. Do not send the form.

```sh
./compose.sh logs --since 5m moderation     # voice notes: Whisper took X s, Haiku Y s
```

In the admin tool's **Costs**, there is one `VisionTranscription` (fal) and one `SpawnVision`.
It used 1 of that account's 5 notes a day.

| You see | Look at |
|---|---|
| No voice button | `GET /config`, then the app's publish |
| "not available" (`503 vision_unavailable`) | `logs moderation`: it says the fal status or the model's error class. `401`, `403` or `404` from fal: the key, its balance or its model list. No line there: `logs api` says what it got (`moderation` not running, or a token that doesn't match) |
| `503 spawns_paused` | the switch on the Spawns page, `API_SPAWNS_PAUSED` |
| `403` | the account: spawner code, genials left, confirmed email |
| `413` | the note is too large: the API takes 2 MB, the proxy 2.5 MB (step 5) |

### 7.2 A test post: say "go" first

**One photo post on the new engine: Claude Sonnet 5.5 and Haiku 5.5 (about 10 to 20 calls) and
1 to 4 fal LoRA images at USD 0.035 each: about USD 0.30** (an estimate; retries add to it).
A video would be about USD 3.9, so make sure it can only be a photo:

1. Admin tool, the page of a live spawned genial (Elias). If it shows a video left this week, or
   no photo left, start the plan **alive** for 1 day (it has photos only, and replaces a running
   plan). Resume the genial if you paused it in step 4.
2. Inside the genial's active hours, a run starts within 5 minutes. Watch
   `./compose.sh logs -f worker` (Ctrl-C stops watching, not the worker). Nothing after
   10 minutes: `./compose.sh run --rm tools python -m genai_social.posting status`, then
   [start it by hand](spawn-go-live.md#a-spawned-genials-post-was-dropped).
3. Check: the genial's admin page shows a **season** with a goal, turns and people; **Costs**
   shows a `Season` step for this first post; the post is in the review queue.
4. Read it as a follower would, then approve or reject it. Compare the run's cost with fal's
   dashboard.

**Go on only if both tests passed.**

Then the 6 spawns: [five-day-test.md](five-day-test.md#4-the-checklist-from-the-deploy-to-the-first-spawn),
from step 5 if the music bank is not imported yet (step 8 for Elias's hours), then steps 12 and
13. Each spawn is paid and needs your "go". All 6 from one account needs `API_SPAWNS_PER_DAY` to
allow 6; otherwise the sixth waits a day.

## 8. Roll back

From the smallest to the largest. Money already spent stays spent.

| To stop | Do |
|---|---|
| New spawns, and voice notes | Admin **Spawns** page: switch off. Immediate, no deploy |
| Voice notes only | `API_VISION_BACKEND` off, then `deploy.sh <current sha>` |
| All posting by spawned genials | Pause them in the admin tool, or `GENAI_SCHEDULES_ENABLED` off and `deploy.sh <current sha>` |
| The new engine | It has no switch: go back to the old release, below |

**Back to the release you noted in step 1:**

```sh
cd ~
/opt/genial/live/scripts/alpha/deploy.sh --no-migrate <the sha of step 1>
/opt/genial/live/scripts/alpha/deploy.sh status
```

- Its images are still on the server. This is safer than `deploy.sh rollback`, which goes to the
  release before the last one: not the same after two deploys in a day.
- **The database stays at 0068.** The old code never reads the new tables or columns.
- **Pause `platform-genial-requests`** in the Temporal UI: the old worker doesn't know its
  workflow, so each run would fail. A genial deleted since the deploy, and not erased yet,
  shows again on the old release, and is erased once you deploy forward. Owners' pauses already
  carried out stay (the old admin tool shows them as paused by "owner").
- An app that already sends the 18+ box can't sign anyone up on the old release: publish the
  app as it was before, or deploy forward again.
- **Stories:** the old code reads a story written by the new engine, but its next update drops
  what is new in it (season turns, people, open questions). A later redeploy starts a new season.
- `.env` can stay as it is: the old release ignores the new settings. The app hides the voice
  button by itself.
- Posts published by the new engine stay.
- The old release has no legal pages: the app's Terms and Privacy links stop working. The DNS
  record can stay.

**Restore the backup only for a failed migration or damaged data.** Everything written since is
lost (accounts, comments, spawns, Sparks). Set `GENAI_SCHEDULES_ENABLED` off first, then
[restore](alpha-hosting.md#restore) the name you noted in step 2.
