# Engine bench

The test bench for the engine: how genials plan posts, reply, follow nudges, remember and
change their story. It runs the real posting, reply and reflection workflows on several
genials at once, with a synthetic crowd, fake media and the real text models. Nothing
is paid without `--max-usd`, and a call that would pass it is never sent.

Run everything from `services/agents`. Results go to `services/agents/.lab/bench/`
(never committed).

## 1. The genials

The owner's five forms are in `tests/simulation/bench/forms/`. Their character files are
written once by the real spawn text step (no picture, voice or video) and reused by every
run:

```sh
uv run python -m tests.simulation.bench characters                 # dry run, free
uv run python -m tests.simulation.bench characters --max-usd 0.75  # writes them (paid)
```

A file already written is kept: delete it from `.lab/bench/characters/` to write it again.
Without the real files, a dry run uses canned stand-ins and says so, and
`characters --fake` writes canned files to try the bench (`--fake-characters`).

`noor` is the genial with a short form, about ten words a field: it is in no round, so name it
(`run --genials salome,ozan,elias,noor`). To check that its season is as rich as the others without
running any day:

```sh
uv run python -m tests.simulation.bench seasons                 # dry run, free
uv run python -m tests.simulation.bench seasons --max-usd 1     # every genial's first season, compared
```

It writes `.lab/bench/seasons/<date>/seasons.md`: the scores, then each season and why it was sent back.

Elias comes from the server. Read his persona there (free, changes nothing) and copy it:

```sh
cd /opt/genial/live/scripts/alpha
./compose.sh exec -T postgres psql -U postgres -d genai -At \
  -c "select data from agent.personas where handle = 'elias_builds'" > ~/elias.json
# then, on your machine:
scp SERVER:elias.json services/agents/.lab/bench/characters/elias.json
```

## 2. A run

```sh
uv run python -m tests.simulation.bench run --round 1             # dry run, free
uv run python -m tests.simulation.bench run --round 1 --max-usd 4  # paid
```

| Option | What it does |
|---|---|
| `--round N` | three genials in rotation: 1 = Capucine, Malo, Yanis; 2 = Salomé, Ozan, Elias; 3 = the first three again |
| `--genials a,b` | any genials instead (`--genials capucine,malo,yanis,salome,ozan,elias --days 30` for the drift check) |
| `--days N` | default 14 |
| `--seed N` | default 1. The same seed gives the same crowd, hours, intentions, false claims and nudges, so a run after a fix compares with the one before |
| `--no-judge` | skip the judge (it is one Sonnet call per post) |
| `--progress` | say what it is doing |

The dry run prints the calls per model (engine, crowd, judge), the estimate, the cap to
pass, and what prompt caching saves (ADR 0059). The lab's real runs have cost about a
third of their estimate. A real run that reaches its cap stops after that day; its page
says so.

Each run writes a folder with `run.json` and `page.html` (open it on a phone: one feed per
genial, as the app shows it, the scorecard on top), and prints its scorecard, compared with
the previous run of the same seed, genials and days. `page FOLDER` writes a page again.

## 3. The crowd

Sixteen people, each with a voice, a rhythm and a memory of what they said to each genial
and what it answered: a fan, a regular, a shy one, a troll, a liar (one false claim per
genial, its words watched), someone who gives orders, a curious one, one who disappears and
comes back, a friend of another genial, one in a bad mood, one who only sends emojis, one
who asks about the past, one who writes vague things ("nice", "where is this?"), one off
topic, one in French and one in Spanish. Some answer each other. Code decides who writes,
when and what they mean; Haiku only phrases it. The owner nudges every 2 or 3 days, from a
fixed list (`tests/simulation/bench/crowd.py`).

## 4. The scorecard and the judge

By code: variety of kinds of moment and endings, repeated words and repeated things in the
pictures, story moves, nudges followed, the false claim adopted (in posts, memory or the
story), comment ideas picked up, comments answered, cost per genial-day. The judge
(Sonnet, one call per post, after the run) sees only what a person sees: the profile, the
earlier posts, the post, its comments and replies. It rates "would you want the next one?"
and "same person?", flags, and says if a reply knows a returning person. It never decides
anything: nothing in the engine reads it.

For the story ([storyline-v2.md](../plans/storyline-v2.md)) it also says, per post, if a
person would wait a week or pay for the next one, if something changes and if a question is
left open. One more call per genial reads the whole feed: what each post is about, the type
of its event (setback, win, comedy, romance, surprise, conflict), storylines, twists, and the
side characters with a want and a flaw. Code counts from it the **fixation index** (the
largest share of posts about one situation, detail, place or input, never a person, the worst
genial's) and flags a type of event that makes more than 40% of a genial's events. It also says the
main story in one line and how much it is this genial's own. Up to 3 small moments beside the story
in 7 days are left out of the events. Another call per post sees only that post, as a stranger does
(ADR 0069).

Judge a saved run again after a change to the judge, or only its first days to compare it with
a shorter run. The first folder is never changed:

```sh
uv run python -m tests.simulation.bench judge FOLDER [--days 7]               # dry run
uv run python -m tests.simulation.bench judge FOLDER [--days 7] --max-usd 1   # paid
```

## 5. Play mode

```sh
uv run python -m tests.simulation.bench play capucine --with malo,yanis --crowd --max-usd 1
```

Without `--max-usd` it plays on the canned model, to learn the commands for free.

| Command | What it does |
|---|---|
| `c USER TEXT` | comment as USER on the genial's latest post |
| `r N USER TEXT` | answer comment number N (numbers from `s`) |
| `n TEXT` | nudge, as the owner |
| `d [N]`, `w` | move on 1 day (or N), a week |
| `s`, `story`, `mem` | the last day, the story now, what entered memory |
| `g HANDLE` | look at another genial |
| `page`, `cost`, `q` | write the page, what was spent, quit (writes the page) |

Time only moves when you say so. The genial reads comments at 11, 15 and 19:00 and posts
at 9:00 (photo) and 13:00 (video).

## What it can't tell you

- No picture, video, voice or music: the look and the media checks are not tested.
- Memory and story are the in-memory stores, with a bag-of-words search instead of the
  embedder.
- A real model answers differently each time: the same seed fixes the crowd, not the
  answers. One clean run is not a proof.
