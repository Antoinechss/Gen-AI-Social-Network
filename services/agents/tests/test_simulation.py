"""The simulation harness: 14 simulated days, on the real workflows with fakes."""

import asyncio
import itertools
import json
import time
from datetime import UTC, datetime, timedelta

import pytest

from genai_social.dev.seed import PERSONAS
from tests.simulation.personas import default_personas, imported, seeded
from tests.simulation.report import PersonaReport, PostReport, SimReport
from tests.simulation.runner import Simulation, simulate
from tests.simulation.scenario import (
    POST_HOUR,
    REFLECTION_HOUR,
    Scenario,
    ScriptedComment,
    default_comments,
)
from tests.timing import scaled

HANDLES = [p.core.handle for p in PERSONAS]
REJECTED = ("mira_moss", 4)
SCENARIO = Scenario(
    days=14,
    comments=default_comments(HANDLES, 14)
    + (ScriptedComment("studio_hands", 0, 12, "early_bird", "First!", 1),),
    rejections={REJECTED: "off-brand"},
)


@pytest.fixture(scope="module")
def run() -> tuple[Simulation, SimReport, float]:
    """One 14 day run, shared by the tests below."""
    simulation = Simulation(list(PERSONAS), SCENARIO)
    started = time.monotonic()
    report = asyncio.run(simulation.run())
    return simulation, report, time.monotonic() - started


def persona(report: SimReport, handle: str) -> PersonaReport:
    return next(p for p in report.personas if p.handle == handle)


def test_14_days_run_in_under_5_minutes(
    run: tuple[Simulation, SimReport, float],
) -> None:
    _, report, seconds = run
    assert report.days == 14
    assert seconds < scaled(300)


def test_every_persona_posts_and_reflects_every_day(
    run: tuple[Simulation, SimReport, float],
) -> None:
    _, report, _ = run
    for handle in HANDLES:
        mine = persona(report, handle)
        assert [post.day for post in mine.posts] == list(range(14))
        assert mine.reflections == 14
        assert mine.checks["posts_failed"] == 0
        assert mine.outcomes() == (
            {"approved": 13, "rejected": 1}
            if handle == REJECTED[0]
            else {"approved": 14}
        )


def test_the_admin_script_decides_and_rejections_reach_memory(
    run: tuple[Simulation, SimReport, float],
) -> None:
    simulation, report, _ = run
    handle, day = REJECTED
    [rejected] = [p for p in persona(report, handle).posts if p.outcome == "rejected"]
    assert (rejected.day, rejected.reason) == (day, "off-brand")
    memory = simulation.memories.of(
        next(p for p in PERSONAS if p.core.handle == handle).core.id
    )
    assert any("off-brand" in text for text in memory.feedback)
    assert len(memory.posts) == 13  # only approved posts become memory posts


def test_time_is_simulated_to_the_minute(
    run: tuple[Simulation, SimReport, float],
) -> None:
    simulation, _, _ = run
    for p in PERSONAS:
        posts = sorted(
            (
                q
                for q in simulation.platform.posts.values()
                if q.persona_id == p.core.id
            ),
            key=lambda q: q.submitted_at,
        )
        gaps = [b.submitted_at - a.submitted_at for a, b in itertools.pairwise(posts)]
        assert all(abs(gap - timedelta(days=1)) < timedelta(seconds=5) for gap in gaps)
        first = posts[0].submitted_at
        assert first.astimezone(UTC).hour == POST_HOUR
        assert first.year == datetime.now(UTC).year  # never years ahead
        assert simulation.clock.now.hour == REFLECTION_HOUR


def test_scripted_comments_are_read_and_answered(
    run: tuple[Simulation, SimReport, float],
) -> None:
    simulation, report, _ = run
    for handle in HANDLES:
        mine = persona(report, handle)
        assert mine.comments_received == 13 * 3 + (handle == "studio_hands")
        assert mine.comments_skipped == 0
        assert 0 < mine.replies <= mine.comments_received
    agents = [c for c in simulation.platform.comments if c.author_is_agent]
    humans = [c for c in simulation.platform.comments if not c.author_is_agent]
    assert len(agents) == sum(persona(report, h).replies for h in HANDLES)
    assert all(c.created_at.year == datetime.now(UTC).year for c in agents + humans)


def test_the_report_lists_posts_checks_arcs_and_signals(
    run: tuple[Simulation, SimReport, float],
) -> None:
    _, report, _ = run
    text = report.render()
    for part in (
        "Simulation of 14 days, 3 personas",
        "@mira_moss",
        "checks:",
        "arcs:",
        "signals:",
    ):
        assert part in text
    data = json.loads(json.dumps(report.to_dict(), default=str))
    mine = data["personas"][0]
    assert {"posts", "outcomes", "checks", "arcs", "signals"} <= mine.keys()
    assert report.llm_calls["PostPlan"] == 14 * 3
    assert report.llm_calls["DailyReflection"] == 14 * 3


def test_a_comment_with_no_published_post_is_skipped_and_reported() -> None:
    early = ScriptedComment("fact_orbit", 0, 12, "too_early", "Hello?")
    scenario = Scenario(days=1, comments=(early,), rejections={("fact_orbit", 0): "no"})
    report = asyncio.run(simulate([PERSONAS[2]], scenario))
    only = report.personas[0]
    assert (only.comments_received, only.comments_skipped) == (0, 1)
    assert only.outcomes() == {"rejected": 1}


def test_a_scenario_must_make_sense() -> None:
    with pytest.raises(ValueError, match="at least one day"):
        Scenario(days=0)
    with pytest.raises(ValueError, match="engagement_hours"):
        Scenario(engagement_hours=(8,))
    with pytest.raises(ValueError, match="engagement_hours"):
        Scenario(engagement_hours=(15, 11))
    with pytest.raises(ValueError, match="hour"):
        ScriptedComment("x", 0, 24, "a", "b")


def test_the_platform_keeps_its_promises() -> None:
    simulation = Simulation(list(PERSONAS[:1]), Scenario(days=1))
    asyncio.run(simulation.run())
    persona_id = PERSONAS[0].core.id
    platform = simulation.platform
    [post] = platform.published(persona_id)
    comment = platform.add_comment(post, "h", "hi", 0, simulation.clock.now)
    key = f"{persona_id}:{comment.comment_id}"

    async def scenario() -> None:
        with pytest.raises(ValueError, match="published"):
            await platform.mark_rejected(post.post_id, "late")
        first = await platform.publish_reply(persona_id, comment.comment_id, "a", key)
        again = await platform.publish_reply(persona_id, comment.comment_id, "b", key)
        assert first == again  # idempotent per key
        replies = [c for c in platform.comments if c.author_is_agent]
        assert [r.text for r in replies] == ["a"]

    asyncio.run(scenario())


def test_the_report_counts_checks() -> None:
    mine = PersonaReport(
        "x",
        posts=[
            PostReport(0, "approved", retries=2),
            PostReport(1, "dropped", reason="max retries"),
        ],
        replies_dropped={"contains a URL": 2},
    )
    assert mine.checks == {
        "post_retries": 2,
        "posts_dropped": 1,
        "posts_failed": 0,
        "replies_dropped": 2,
    }


def test_the_imported_personas_are_the_default() -> None:
    handles = [p.core.handle for p in default_personas()]
    assert handles == [p.core.handle for p in imported()]
    assert handles == [
        "freddy_onset",
        "livia_explores",
        "marcus_lim",
        "mike_bali_surf",
        "noah_mensah",
    ]
    assert [p.core.handle for p in seeded()] == HANDLES


def test_14_days_with_the_imported_personas() -> None:
    personas = default_personas()
    handles = [p.core.handle for p in personas]
    scenario = Scenario(days=14, comments=default_comments(handles, 14))
    report = asyncio.run(simulate(personas, scenario))
    assert [p.handle for p in report.personas] == handles
    for mine in report.personas:
        assert mine.outcomes() == {"approved": 14}
        assert mine.reflections == 14
        assert mine.checks["posts_failed"] == 0
        assert mine.comments_received == 13 * 3
        assert 0 < mine.replies <= mine.comments_received


PIPELINE_STEPS = {
    "Observe", "Reflect", "Plan", "DraftText", "WriteSpec", "TextCritique",
    "Generate", "MediaCritique", "SubmitForReview",
}  # fmt: skip


def test_the_memory_records_posts_replies_and_decisions(
    run: tuple[Simulation, SimReport, float],
) -> None:
    _, report, _ = run
    for handle in HANDLES:
        mine = persona(report, handle)
        approved = mine.outcomes().get("approved", 0)
        assert mine.events.get("post_published", 0) == approved
        assert mine.events.get("post_rejected", 0) == mine.outcomes().get("rejected", 0)
        assert mine.events.get("reply_sent", 0) == mine.replies
        assert mine.decisions["Plan"] == 14 and mine.decisions["SubmitForReview"] == 14
        assert PIPELINE_STEPS <= set(mine.decisions) or handle == "studio_hands"
        assert {"Observe", "Reflect", "Plan", "SubmitForReview"} <= set(mine.decisions)


def test_the_decision_trace_is_in_simulated_time(
    run: tuple[Simulation, SimReport, float],
) -> None:
    simulation, _, _ = run
    first_day = simulation.at(0, 0).date()
    last_day = simulation.at(13, 23).date()
    assert simulation.story.trace
    for record in simulation.story.trace:
        assert first_day <= record.at.date() <= last_day
        assert record.run_id is None or record.step != "Plan"
    plans = [r for r in simulation.story.trace if r.step == "Plan"]
    assert {r.at.hour for r in plans} == {POST_HOUR}
    assert all(r.reasoning and r.output["topic"] for r in plans)


def test_a_rejected_post_is_remembered_as_not_published(
    run: tuple[Simulation, SimReport, float],
) -> None:
    simulation, _, _ = run
    handle, _ = REJECTED
    who = next(p for p in PERSONAS if p.core.handle == handle)
    notes = [
        e
        for owner, e, _ in simulation.story.events.values()
        if owner == who.core.id and e.kind == "post_rejected"
    ]
    [note] = notes
    assert note.text.startswith("Not published:") and "off-brand" in note.text


def test_a_person_deleting_a_comment_erases_its_reply_from_memory(
    run: tuple[Simulation, SimReport, float],
) -> None:
    from genai_social.agents.reasoning.erasure import erase_deleted_comments

    simulation, _, _ = run
    story, platform = simulation.deps.story, simulation.platform
    assert story is not None
    pid = next(p.core.id for p in PERSONAS if p.core.handle == "studio_hands")
    since = datetime(2000, 1, 1, tzinfo=UTC)

    async def scenario() -> tuple[int, int]:
        replies = [
            e for e in await story.events_since(pid, since) if e.kind == "reply_sent"
        ]
        victim = next(c for c in platform.comments if c.comment_id in replies[0].refs)
        platform.person_deletes(victim)
        erased = await erase_deleted_comments(story, platform, pid)
        remaining = [
            e for e in await story.events_since(pid, since) if e.kind == "reply_sent"
        ]
        assert victim.comment_id not in {r for e in remaining for r in e.refs}
        return erased, len(replies) - len(remaining)

    erased, lost = asyncio.run(scenario())
    assert erased >= 1 and lost == 1


def test_reflection_writes_summaries_signals_and_chapters(
    run: tuple[Simulation, SimReport, float],
) -> None:
    _, report, _ = run
    for handle in HANDLES:
        mine = persona(report, handle)
        assert mine.day_summaries >= 13, handle
        assert mine.chapters >= 1, handle
        assert 1 <= len(mine.signals) <= 3 * report.days, handle


def test_arcs_open_and_close_within_7_to_14_days_and_the_outline_is_rewritten_daily(
    run: tuple[Simulation, SimReport, float],
) -> None:
    from genai_social.agents.reasoning.storyline import mode_of

    simulation, _, _ = run
    for p in PERSONAS:
        versions = simulation.story.stories[p.core.id]
        states = [v.state for v in versions]
        if mode_of(p) == "topic":
            assert all(s.main_arc is None and not s.outline for s in states)
            continue
        closed = states[-1].arc_history
        assert closed, p.core.handle  # arcs close within the 14 days
        opened = {s.main_arc.title: s.main_arc for s in states if s.main_arc}
        for done in closed:
            started = opened[done.title].started_on
            assert 7 <= (done.closed_on - started).days <= 14
        assert all(7 <= a.target_days <= 14 for a in opened.values())
        # The outline is rewritten every day: a version a day, by the reflection.
        days = {v.created_at.date() for v in versions if v.by == "reflection"}
        assert len(days) >= 13
        assert all(len(s.outline) <= 3 and len(s.side_threads) <= 3 for s in states)
        # A new arc opens the day after one closes, never the same day.
        for old, new in itertools.pairwise(closed):
            assert (opened[new.title].started_on - old.closed_on).days == 1


def test_a_topic_persona_has_a_queue_fed_by_what_the_audience_asked(
    run: tuple[Simulation, SimReport, float],
) -> None:
    simulation, _, _ = run
    topic = next(p for p in PERSONAS if p.core.story_mode == "topic")
    last = simulation.story.stories[topic.core.id][-1].state
    sources = {item.source for item in last.topic_queue}
    assert last.mode == "topic" and "comment" in sources  # fed by signals
