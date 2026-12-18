"""The engine bench (tests/simulation/bench/): its crowd is the same for the same seed,
and a canned run records what each genial did, what people wrote and the judge's view."""

import asyncio
import itertools
from collections import Counter

import pytest

from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import FakeSpawnLLM
from genai_social.spawn.form import check_form
from tests.simulation.bench import characters as chars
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
    assert chars.form_names() == ["capucine", "malo", "ozan", "salome", "yanis"]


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
