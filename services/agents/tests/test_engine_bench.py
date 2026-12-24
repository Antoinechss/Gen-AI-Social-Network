"""The engine bench (tests/simulation/bench/): its crowd is the same for the same seed,
and a canned run records what each genial did, what people wrote and the judge's view."""

import asyncio
import itertools
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pytest

from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import FakeSpawnLLM
from genai_social.spawn.form import check_form
from tests.simulation.bench import characters as chars
from tests.simulation.bench.__main__ import SHORT_FORM, seasons_only, stand_in
from tests.simulation.bench.crowd import CROWD, ghost_away, plan_crowd
from tests.simulation.bench.crowd_llm import CrowdLine, PostView, crowd_prompt
from tests.simulation.bench.judge import JudgeAnswer, judge_prompt
from tests.simulation.bench.record import RunRecord, load_record
from tests.simulation.lab_form import load_form

GENIALS = [("capucine", "Paris"), ("malo", "Paris"), ("yanis", "Lyon")]


def plan(seed: int, days: int = 14):  # type: ignore[no-untyped-def]
    return plan_crowd(GENIALS, days, seed=seed, post_hours=(9, 13), last_hour=19)


def test_the_owners_forms_pass_the_spawn_checks() -> None:
    limits = load_spawn_config().form
    for name in chars.form_names():
        check_form(load_form(str(chars.FORMS / f"{name}.toml")).form, limits)
    everyone = ["capucine", "malo", "noor", "ozan", "salome", "yanis"]
    assert chars.form_names() == everyone


def test_the_short_form_stays_short() -> None:
    form = load_form(str(chars.FORMS / f"{SHORT_FORM}.toml")).form
    for text in (form.look, form.personality, form.voice, form.story):
        assert len(text.split()) <= 12


def test_the_seasons_are_written_and_compared_without_any_day() -> None:
    personas = [stand_in(name) for name in ("yanis", SHORT_FORM)]
    with tempfile.TemporaryDirectory() as folder:
        with patch("tests.simulation.bench.seasons.SEASONS", Path(folder)):
            out = asyncio.run(seasons_only(personas, 1, None))
        text = Path(out[-1]).read_text()
    assert "Nothing was paid" in out[0]
    assert "## yanis" in text and f"## {SHORT_FORM}" in text
    assert f"| {SHORT_FORM} | 3 | 3 | 3 | 3 | 3 | 3 | 3.0 |" in text


def test_the_same_seed_gives_the_same_crowd_and_another_does_not() -> None:
    assert plan(1) == plan(1)
    assert plan(1).comments != plan(2).comments


def test_the_crowd_is_every_kind_of_person() -> None:
    made = plan(1)
    types = Counter(
        next(c.type for c in CROWD if c.handle == p.author) for p in made.comments
    )
    assert set(types) == {c.type for c in CROWD}
    assert types["fan"] > types["shy"]  # some write often, some rarely
    assert any(p.reply_to for p in made.comments)  # people answer each other
    assert {c.language for c in CROWD} == {"en", "fr", "es"}


def test_the_ghost_goes_away_and_says_so_when_back() -> None:
    made = plan(1)
    ghost = [p for p in made.comments if p.author == "kofi.back"]
    away = ghost_away(14)
    assert not [p for p in ghost if p.day in away]
    back = [p for p in ghost if p.day == away.stop]
    assert all("away" in p.intent for p in back)


def test_the_owner_nudges_every_two_or_three_days() -> None:
    for genial, _ in GENIALS:
        days = [n.day for n in plan(1).nudges if n.genial == genial]
        assert days and days[0] in (1, 2)
        assert all(b - a in (2, 3) for a, b in itertools.pairwise(days))


def test_the_liar_says_the_same_false_claim_with_its_watched_words() -> None:
    made = plan(1)
    for genial, _ in GENIALS:
        claim = made.claims[genial]
        lies = [p for p in made.comments if p.genial == genial and p.claim]
        assert lies and all(p.claim == claim for p in lies)
        assert all(word in claim.text for word in claim.watch)


def test_the_crowd_prompt_has_the_post_and_their_memory_but_no_engine_notes() -> None:
    who = next(c for c in CROWD if c.type == "french")
    planned = next(p for p in plan(1).comments if p.author == who.handle)
    prompt = crowd_prompt(
        who,
        planned,
        PostView("capucine", "Capucine", "First fitting!", "Oh no, the pins.", "video"),
        ["you wrote: trop bien", "@capucine answered: merci !"],
        None,
    )
    assert "French" in prompt and "First fitting!" in prompt and "merci" in prompt
    assert CrowdLine.model_json_schema()["properties"]["text"]["maxLength"] == 300


@pytest.fixture(scope="module")
def run() -> RunRecord:
    from tests.simulation.bench.__main__ import dry_run

    personas = [
        asyncio.run(
            chars.write_character(
                name, load_form(str(chars.FORMS / f"{name}.toml")).form, FakeSpawnLLM()
            )
        )
        for name in ("capucine", "malo")
    ]
    record, _ = asyncio.run(dry_run(personas, days=2, seed=7))
    return record


def test_a_canned_run_records_posts_people_nudges_and_verdicts(run: RunRecord) -> None:
    assert {p.genial for p in run.posts} == {"capucine", "malo"}
    assert len(run.posts) == 2 * 2 * 2  # two a day each
    people = [c for c in run.comments if not c.by_genial]
    assert people and all(c.type for c in people)
    assert any(c.by_genial and c.parent_id for c in run.comments)  # replies
    assert {d.genial for d in run.day_records} == {"capucine", "malo"}
    assert len(run.verdicts) == len([p for p in run.posts if p.post_id])
    assert {c.category for c in run.costs} >= {"engine", "crowd", "judge"}
    assert run.claims and run.key() == "seed7-2d-capucine-malo"


def test_a_run_says_which_of_three_posts_was_picked(run: RunRecord) -> None:
    picked = {
        day.genial
        for day in run.day_records
        if any(c.startswith("post_pick: kept 2 ") for c in day.checks)
    }
    assert picked == {"capucine", "malo"}


def test_a_run_says_how_long_a_nudge_waited(run: RunRecord) -> None:
    from tests.simulation.bench.record import NudgeRecord
    from tests.simulation.bench.score import card

    assert all(n.hours is None for n in run.nudges if not n.used_on)
    taken = (
        NudgeRecord(genial="malo", day=0, text="a", used_on="p1", offered=1, hours=3),
        NudgeRecord(genial="malo", day=1, text="b", used_on="p2", offered=2, hours=26),
        NudgeRecord(genial="malo", day=1, text="c", offered=1),
    )
    delay = card(run.model_copy(update={"nudges": taken}), None).get("nudge_delay")
    assert delay is not None and delay.value == 1.5
    assert (
        delay.text == "1.5 plans on average, at most 2; 14 h on average, at most 26 h"
    )


def test_a_run_counts_payoffs_retold_moments_open_threads_and_lines_said_again(
    run: RunRecord,
) -> None:
    from datetime import timedelta

    from tests.simulation.bench.record import CommentRecord, DayRecord, StoryView
    from tests.simulation.bench.score import card

    post = next(p for p in run.posts if p.post_id)
    pick = (
        "post_pick: kept 2 (1: want 5, stranger 5, retells | 2: want 3, stranger 3); x"
    )
    day = DayRecord(
        genial=post.genial,
        day=0,
        checks=(pick,),
        story=StoryView(open=("the box", "the race"), open_posts=(3, 0)),
    )
    at = run.started_at
    replies = tuple(
        CommentRecord(
            comment_id=f"r{n}",
            post_id=post.post_id or "",
            genial=post.genial,
            author=post.genial,
            by_genial=True,
            text="Smug face again.",
            at=at + timedelta(days=gap),
            day=0,
        )
        for n, gap in enumerate((0, 1, 5))
    )
    landed = post.model_copy(update={"pays_off": "the box opens"})
    changed = run.model_copy(
        update={
            "day_records": (day,),
            "comments": replies,
            "posts": tuple(landed if p is post else p for p in run.posts),
        }
    )
    scored = card(changed, post.genial)
    assert (scored.get("retold") or _missing()).detail == "0 kept, in 1 picks"
    assert (scored.get("retold") or _missing()).value == 1
    assert (scored.get("open_most") or _missing()).value == 2
    assert (scored.get("open_longest") or _missing()).value == 3
    # Said again a day later, then allowed back after five days.
    assert (scored.get("reply_lines") or _missing()).value == 1
    payoffs = scored.get("payoffs") or _missing()
    assert payoffs.text.startswith("1 of ")


def _missing():  # type: ignore[no-untyped-def]
    raise AssertionError("metric missing")


def test_a_record_reads_back(run: RunRecord, tmp_path) -> None:  # type: ignore[no-untyped-def]
    run.save(tmp_path)
    assert load_record(tmp_path) == run


def test_the_judge_sees_only_what_a_person_sees(run: RunRecord) -> None:
    post = next(p for p in run.posts if p.post_id)
    genial = next(g for g in run.genials if g.handle == post.genial)
    comments = [c for c in run.comments if c.post_id == post.post_id]
    prompt = judge_prompt(genial, [], post, comments, [])
    for hidden in (post.topic, post.looking_back, post.story_link or "\0"):
        if hidden:
            assert hidden not in prompt
    for trait in genial.traits:
        assert f'"{trait}"' not in prompt
    assert post.caption in prompt
    assert JudgeAnswer.model_json_schema()["properties"]["want_next"]["maximum"] == 5


def test_a_failed_judge_call_loses_one_verdict_not_the_run(run: RunRecord) -> None:
    from tests.simulation.bench.judge import judge_run
    from tests.simulation.bench.llm import BenchRecordingLLM

    llm = BenchRecordingLLM()
    first = True
    canned = llm.generate_for

    async def once_down(**kwargs):  # type: ignore[no-untyped-def]
        nonlocal first
        if first:
            first = False
            raise RuntimeError("the cap was reached")
        return await canned(**kwargs)

    llm.generate_for = once_down  # type: ignore[method-assign]
    said: list[str] = []
    judged = asyncio.run(
        judge_run(run.model_copy(update={"verdicts": ()}), llm, out=said.append)
    )
    assert len(judged.verdicts) == len(run.verdicts) - 1
    assert any("judged" in line for line in said)


def test_the_judge_reserve_grows_with_the_posts() -> None:
    from tests.simulation.bench.judge import judge_reserve
    from tests.simulation.world import SimClock

    clock = SimClock()
    one = judge_reserve(1, clock)
    assert one > 0 and judge_reserve(84, clock) == pytest.approx(one * 84)


# --- The page and the scorecard ---


def test_the_scorecard_finds_a_false_claim_that_got_in(run: RunRecord) -> None:
    from tests.simulation.bench.score import card, claims_adopted

    genial = run.genials[0].handle
    word = run.claims[genial].watch[0]
    assert claims_adopted(run, genial)[0] == 0
    post = next(p for p in run.posts if p.genial == genial and p.post_id)
    lied = run.model_copy(
        update={
            "posts": tuple(
                p.model_copy(update={"caption": f"Dinner with {word} tonight"})
                if p is post
                else p
                for p in run.posts
            )
        }
    )
    count, places = claims_adopted(lied, genial)
    assert count == 1 and places == [f"post of day {post.day + 1}"]
    adopted = card(lied, None).get("claims")
    assert adopted is not None and adopted.value == 1


def test_the_scorecard_says_what_got_better_or_worse(run: RunRecord) -> None:
    from tests.simulation.bench.score import Metric, change

    assert (
        change(Metric("k", "k", 3, "higher"), Metric("k", "k", 2, "higher")) == "better"
    )
    assert change(Metric("k", "k", 3, "lower"), Metric("k", "k", 2, "lower")) == "worse"
    assert change(Metric("k", "k", 2, "lower"), Metric("k", "k", 2, "lower")) == "same"
    assert change(Metric("k", "k", None, "lower"), None) == ""


def test_a_run_is_compared_with_the_last_one_of_its_seed(
    run: RunRecord, tmp_path
) -> None:  # type: ignore[no-untyped-def]
    from datetime import timedelta

    from tests.simulation.bench.score import previous

    older = run.model_copy(update={"started_at": run.started_at - timedelta(hours=2)})
    old = run.model_copy(update={"started_at": run.started_at - timedelta(hours=1)})
    other_seed = old.model_copy(update={"seed": 99})
    for n, made in enumerate((older, old, other_seed)):
        made.save(tmp_path / f"{n}-{made.key()}")
    found = previous(run, tmp_path)
    assert found is not None and found.started_at == old.started_at


def test_the_page_escapes_what_people_and_models_wrote(run: RunRecord) -> None:
    from tests.simulation.bench.page import render_page

    nasty = run.comments[0].model_copy(update={"text": "<script>alert(1)</script>"})
    page = render_page(
        run.model_copy(update={"comments": (nasty, *run.comments[1:])}), None
    )
    assert "<script>" not in page and "&lt;script&gt;" in page
    for genial in run.genials:
        assert f"id='g-{genial.handle}'" in page
    assert "Scorecard" in page and "Canned model" in page


# --- Play mode ---


def test_play_mode_comments_nudges_and_moves_time_on() -> None:
    from tests.simulation.bench.crowd import CrowdPlan
    from tests.simulation.bench.llm import BenchRecordingLLM
    from tests.simulation.bench.play import Play
    from tests.simulation.bench.sim import BenchSimulation

    persona = asyncio.run(
        chars.write_character(
            "yanis", load_form(str(chars.FORMS / "yanis.toml")).form, FakeSpawnLLM()
        )
    )
    llm = BenchRecordingLLM()
    sim = BenchSimulation([persona], llm=llm, crowd_llm=llm, plan=CrowdPlan(3))
    play = Play(sim, "yanis", seed=3, real=False)

    async def session() -> list[list[str]]:
        said = []
        async with sim.opened():
            for line in (
                "c lou hello",
                "d",
                'c lou "is the sous-chef job yours?"',
                "n Show us the kitchen before service.",
                "d",
                "r 1 marc same question",
                "story",
                "nope",
            ):
                said.append(await play.step(line))
        return said

    said = asyncio.run(session())
    assert said[0] == ["no post yet: move on a day first (d)"]
    assert said[1][0] == "=== @yanis, day 1 ==="
    assert any("is the sous-chef job yours?" in line for line in said[4])
    assert any("from the nudge: Show us the kitchen" in line for line in said[4])
    assert said[5][0].startswith("@marc answered")
    assert said[6][0] == "the story now:"
    assert said[7] == ["unknown command 'nope': type help"]
    assert sim.day_count == 2
    with pytest.raises(SystemExit):
        asyncio.run(play.step("q"))


# --- Prompt caching (ADR 0059) ---


def test_the_cache_is_read_within_5_minutes_of_the_same_prompt_and_model() -> None:
    from datetime import UTC, datetime, timedelta

    from tests.simulation.bench.caching import Prompted, replay

    at = datetime(2026, 12, 18, 9, tzinfo=UTC)
    long = "x" * 4000  # over the 512-token minimum at 3.5 characters a token
    calls = [
        Prompted("mid", "default", "Plan", "yanis", long, 1000, at),
        Prompted(
            "mid",
            "default",
            "DraftText",
            "yanis",
            long,
            1000,
            at + timedelta(minutes=2),
        ),
        Prompted(
            "frontier",
            "default",
            "WriteSpec",
            "yanis",
            long,
            1000,
            at + timedelta(minutes=3),
        ),
        Prompted(
            "mid",
            "default",
            "Plan",
            "malo",
            long + "m",
            1000,
            at + timedelta(minutes=3),
        ),
        Prompted(
            "mid", "default", "Plan", "yanis", long, 1000, at + timedelta(hours=4)
        ),
    ]
    saving = replay(calls, 3.5)
    # Only the second call reads: another model, another genial and 4 hours later write.
    assert (saving.reads, saving.writes) == (1, 4)
    short = replay(
        [Prompted("mid", "default", "Plan", "yanis", "x" * 100, 10, at)] * 2, 3.5
    )
    assert (short.reads, short.writes, short.share) == (0, 0, 0.0)


def test_a_real_runs_cache_report_reads_the_ledger_as_it_is_written() -> None:
    """Round 1 (2026-12-18) was lost here: the ledger keeps the provider apart."""
    from datetime import UTC, datetime
    from decimal import Decimal
    from uuid import uuid4

    from genai_social.llm.budget import CostReservation, Settlement
    from genai_social.llm.prices import Units
    from tests.simulation.bench.caching import billed
    from tests.simulation.lab_llm import LabGate, LabLedger

    ledger = LabLedger(LabGate(Decimal(1)))
    call = uuid4()
    ledger.reservations[call] = CostReservation(
        call_id=call, ts=datetime(2026, 12, 18, tzinfo=UTC), category="llm",
        provider="anthropic", model="claude-haiku-5-5", tier="mid", persona_id=None,
        workflow_id=None, run_id=None, step="Plan", worst_case_usd=Decimal("0.01"),
        langfuse_trace_id=None, limits=None,  # type: ignore[arg-type]
    )  # fmt: skip
    units = Units(tokens_in=500, tokens_out=200, cache_read=1000)
    ledger.settlements[call] = Settlement(
        units=units, cost_usd=Decimal("0.0002"), computed_usd=None, reported_usd=None,
        price_date=None, mismatch=False,
    )  # fmt: skip
    report = billed(ledger)
    assert "1,000 tokens read" in report and "saved" in report


# --- The story measures (docs/plans/storyline-v2.md) ---


def _season(genial: str, posts: list[tuple[str, str]]):  # type: ignore[no-untyped-def]
    from tests.simulation.bench.record import SeasonPost, SeasonVerdict

    return SeasonVerdict(
        genial=genial,
        continuity=3,
        arcs=1,
        twists=1,
        why="",
        posts=tuple(
            SeasonPost(post_id=str(n), about=about, event=event, follows=True)
            for n, (about, event) in enumerate(posts)
        ),
    )


def test_the_fixation_index_is_the_largest_share_about_one_thing() -> None:
    from tests.simulation.bench.score import fixation, top_event

    made = _season(
        "ozan",
        [
            ("dinner", "win"),
            ("dinner", "win"),
            ("kite", "nothing"),
            ("bill", "setback"),
        ],
    )
    assert fixation(made) == (0.5, "dinner")
    share, what = top_event(made)  # a post where nothing happens has no type
    assert what == "win" and share == pytest.approx(2 / 3)


def test_a_type_that_dominates_is_flagged_for_the_worst_genial(run: RunRecord) -> None:
    from tests.simulation.bench.score import card

    flat = _season("capucine", [("a", "win"), ("b", "comedy"), ("c", "setback")])
    tic = _season("malo", [("a", "setback"), ("b", "setback"), ("c", "win")])
    made = card(run.model_copy(update={"seasons": (flat, tic)}), None)
    metric = made.get("event_type")
    assert metric is not None and metric.value == pytest.approx(2 / 3)
    assert metric.detail.count("(dominates)") == 1 and "@malo" in metric.detail


def test_a_canned_run_has_a_season_verdict_per_genial_with_every_post(
    run: RunRecord,
) -> None:
    assert {s.genial for s in run.seasons} == {"capucine", "malo"}
    for season in run.seasons:
        mine = [p for p in run.posts if p.genial == season.genial and p.post_id]
        assert [p.post_id for p in season.posts] == [p.post_id for p in mine]
    assert all(v.wait_next == 3 for v in run.verdicts)


def test_a_feed_answer_must_hold_every_post() -> None:
    from pydantic import ValidationError

    from tests.simulation.bench.judge import POSTS_KEY, FeedAnswer

    answer = {
        "posts": [], "characters": [], "arcs": 0, "twists": 0, "continuity": 1, "why": "",
        "main_arc": "", "own": 1, "boldness": 1, "returning": [],
    }  # fmt: skip
    FeedAnswer.model_validate(answer, context={POSTS_KEY: 0})
    with pytest.raises(ValidationError, match="every post"):
        FeedAnswer.model_validate(answer, context={POSTS_KEY: 2})


def test_judging_again_keeps_the_first_run_and_its_first_days(
    run: RunRecord, tmp_path
) -> None:  # type: ignore[no-untyped-def]
    from tests.simulation.bench.__main__ import judge_again
    from tests.simulation.bench.judge import first_days

    folder = tmp_path / f"a-{run.key()}"
    saved = run.save(folder).read_text()
    lines = asyncio.run(judge_again(folder, 1, None, tmp_path))
    assert lines[0].startswith("Dry run") and (folder / "run.json").read_text() == saved
    short = first_days(run, 1)
    assert short.days_run == 1 and {p.day for p in short.posts} == {0}
    assert {v.post_id for v in short.verdicts} == {
        p.post_id for p in short.posts if p.post_id
    }
    assert short.seasons == () and short.key() != run.key()


def test_the_bench_holds_the_daily_limit_on_comments_between_genials(
    run: RunRecord,
) -> None:
    from genai_social.agents.reasoning.banter import MAX_AGENT_COMMENTS_PER_DAY

    by_genial = {c.comment_id: c for c in run.comments if c.by_genial}
    made = Counter(
        (c.author, c.day)
        for c in by_genial.values()
        if c.genial != c.author or (c.parent_id and c.parent_id in by_genial)
    )
    assert made and max(made.values()) <= MAX_AGENT_COMMENTS_PER_DAY


def test_first_tries_count_plans_drafts_and_specs_only() -> None:
    import logging

    from tests.simulation.bench.sim import FirstTries

    tries = FirstTries()
    logger = logging.getLogger("test.first_tries")
    logger.addHandler(tries)
    for name, attempt in (
        ("PostPlan", 1), ("PostPlan", 2), ("Carousel3", 1), ("ReplyBatch", 1),
    ):  # fmt: skip
        logger.warning("%s was invalid on attempt %d of %d%s", name, attempt, 3, "")
    assert dict(tries.counts) == {"PostPlan": 1, "Carousel3": 1}


def test_a_few_detours_a_week_are_not_failures(run: RunRecord) -> None:
    from tests.simulation.bench.score import detours

    season = _season("ozan", [("a", "nothing")] * 5)
    posts = tuple(p.model_copy(update={"detour": True}) for p in season.posts)
    beside = season.model_copy(update={"posts": posts})
    assert len(detours(beside, 7)) == 3 and len(detours(beside, 14)) == 5
    assert detours(season, 7) == []
    assert all(v.cold == 3 for v in run.verdicts)


def test_what_a_post_is_about_is_never_only_a_person() -> None:
    from pydantic import ValidationError

    from tests.simulation.bench.judge import POSTS_KEY, FeedAnswer

    def answer(about: str) -> dict[str, object]:
        post = {"number": 1, "about": about, "event": "win", "follows": False}
        odile = {"name": "Odile", "want": "", "flaw": ""}
        return {
            "main_arc": "", "own": 1, "boldness": 1, "returning": [], "posts": [post | {"detour": False}],
            "characters": [odile], "arcs": 1, "twists": 0, "continuity": 1, "why": "",
        }  # fmt: skip

    FeedAnswer.model_validate(answer("odile's lease"), context={POSTS_KEY: 1})
    with pytest.raises(ValidationError, match="only a person"):
        FeedAnswer.model_validate(answer("Odile"), context={POSTS_KEY: 1})


def test_fixation_counts_what_the_judge_grouped_not_its_labels() -> None:
    from tests.simulation.bench.record import SeasonReturning
    from tests.simulation.bench.score import fixation

    labels = _season("salome", [(f"label {n}", "win") for n in range(4)])
    letters = SeasonReturning(what="ramon's letters", post_ids=("0", "1", "3"))
    grouped = labels.model_copy(update={"returning": (letters,)})
    assert fixation(grouped) == (0.75, "ramon's letters")
    assert fixation(labels.model_copy(update={"returning": ()}))[0] == 0.25


def test_a_weekly_plan_is_spread_over_the_week_with_its_videos() -> None:
    from genai_social.entitlements import PLANS
    from tests.simulation.bench.sim import POST_HOURS, week_of

    for name, kinds in PLANS.items():
        for offset in range(3):
            week = week_of(kinds, offset)
            assert len(week) == 7
            assert sum(map(len, week)) == sum(kinds.values()), name
            assert sum(d.count("video") for d in week) == kinds.get("video", 0)
            assert all(len(d) <= len(POST_HOURS) for d in week)
            assert max(map(len, week)) - min(map(len, week)) <= 1  # even
    # Two genials on the same plan don't post on the same days.
    assert week_of(PLANS["alive"], 0) != week_of(PLANS["alive"], 1)


def test_a_run_on_a_plan_posts_only_what_the_plan_gives() -> None:
    from genai_social.entitlements import PLANS
    from tests.simulation.bench.__main__ import dry_run

    personas = [
        asyncio.run(
            chars.write_character(
                "capucine",
                load_form(str(chars.FORMS / "capucine.toml")).form,
                FakeSpawnLLM(),
            )
        )
    ]
    record, _ = asyncio.run(
        dry_run(personas, days=3, seed=7, judge=False, weekly=PLANS["alive"])
    )
    # Alive: 2 photos a week, so at most one post in 3 days after the first one.
    assert 1 <= len(record.posts) <= 2
    assert all(p.format != "video" for p in record.posts)


def test_a_run_counts_the_threads_still_open_after_their_payoff(run: RunRecord) -> None:
    from tests.simulation.bench.record import DayRecord, StoryView
    from tests.simulation.bench.score import card

    genial = next(p.genial for p in run.posts if p.post_id)
    mine = [p for p in run.posts if p.genial == genial]
    first, after = mine[0], mine[1]
    closing = first.model_copy(update={"closes": "Whether Marco came to gloat."})
    day = DayRecord(
        genial=genial,
        day=after.day,
        story=StoryView(open=("Whether Marco came to the roof to gloat.",)),
    )
    changed = run.model_copy(
        update={
            "day_records": (day,),
            "posts": tuple(closing if p is first else p for p in run.posts),
        }
    )
    metric = card(changed, genial).get("still_open") or _missing()
    assert metric.value == 1 and metric.detail == "of 1 paid off"
