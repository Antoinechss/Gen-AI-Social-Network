# Engine lab

Try a genial on a script of comments and nudges with the real text models, without the app,
the server, a database or any media. It runs the real posting, reply and reflection
workflows (`services/agents/tests/simulation/`) and writes one page per genial to read:
the replies, what entered memory, the story's changes and the planned posts.

For several genials at once with a synthetic crowd, a scorecard, a judge and a play
mode, use the engine bench (docs/runbooks/engine-bench.md).

Run everything from `services/agents`.

## 1. Dry run (free)

```sh
uv run python -m tests.simulation.lab
```

It plays the scenario on the offline model and prints the calls per model, an estimated
cost in USD and the cap to pass.

## 2. Real run (paid)

It needs `ANTHROPIC_API_KEY` (the environment or `.env`). Every call is printed with the
model and its worst-case estimate, and a call that would pass `--max-usd` is not sent:
the run then stops after that day. The cap counts what was really spent plus the call in
flight.

```sh
uv run python -m tests.simulation.lab --max-usd 1.75 --progress
```

The pages are written to `services/agents/.lab/` (never committed).

| Option | What it does |
|---|---|
| `--scenario NAME` or a file | default `rules`: the four engine rules, trolls and a regular; `ten`: the same 5 days and 5 more (10 days, about USD 2 real) |
| `--persona FILE` | a persona JSON file (repeatable); default: the fictional `juno` |
| `--form FILE` | a spawn form `.toml` (or a name in `lab_forms/`): the character file is written from it first; `--form brutus --scenario tics` is the caricature case (ADR 0054) |
| `--days N` | only the first N days, to spend less |
| `--out DIR` | where the pages go |

## A genial from the server

On the server, read its persona (free, changes nothing), then copy the file to your machine:

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh exec -T postgres psql -U postgres -d genai -At \
  -c "select data from agent.personas where handle = 'elias_builds'" > ~/elias.json
```

## Writing a scenario

See `tests/simulation/scenarios/rules.toml`: `[[comment]]` (day from 1, hour, account,
text) and `[[nudge]]` (day, hour, text). `case` and `expect` are printed next to the
answer. `watch` lists words of a false claim: the page shows every reply, post, memory
item and story line they turn up in.

## What it can't tell you

- No picture or video is made: the look, the voice, the music and the media checks are not
  tested.
- Memory and story are the in-memory stores, with a bag-of-words search instead of the
  local embedder: what gets recalled can differ on the server.
- Likes and views are invented, and there are no comments between genials (each runs alone).
- A real model answers differently each time: one clean run is not a proof.
