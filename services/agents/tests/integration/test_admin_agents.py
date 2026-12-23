"""The agent pages and the decision timeline, over real memory (issue #105)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.agents import (
    AgentError,
    NoSuchAgent,
    PostgresAgentStore,
)
from genai_social.admin.app import create_app
from genai_social.admin.signals import SignalFailed
from genai_social.agents.schemas.memory import (
    DaySummary,
    DecisionRecord,
    NewCanonFact,
    NewEvent,
    NewRelationship,
    NewSignal,
    StoryState,
)
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.pauses import paused_personas
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.personas.archive import clear_archived, set_archived
from tests.helpers import EMBODIED
from tests.integration.db import run_db, sql
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)
PID = EMBODIED.core.id
HANDLE = EMBODIED.core.handle


def stores(sessions: Sessions) -> tuple[PostgresStoryStore, PostgresAgentStore]:
    story = PostgresStoryStore(sessions, FakeEmbedder())
    return story, PostgresAgentStore(sessions, story, clock=lambda: NOW)


async def remember(sessions: Sessions) -> None:
    await PostgresPersonaRepository(sessions).upsert(EMBODIED)
    story, _ = stores(sessions)
    await story.add_canon(PID, NewCanonFact(kind="name", text="<b>Ada</b>"), "test")
    await story.add_event(PID, NewEvent(kind="other", text="Saw a comet", at=NOW))
    await story.save_day_summary(PID, DaySummary(day=NOW.date(), text="A quiet day"))
    await story.save_relationship(
        PID,
        NewRelationship(
            kind="side_character", key="Bo", relation="friend", strength=0.5
        ),
        "test",
    )
    await story.add_signal(
        PID,
        NewSignal(day=NOW.date(), theme="comets", text="More", comment_ids=(uuid4(),)),
    )
    await story.save_story_state(PID, StoryState(), "test", "first")


def test_a_page_shows_every_layer_and_the_timeline_filters(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        [line] = await agents.agents()
        assert line.handle == HANDLE
        memory = await agents.memory(HANDLE)
        assert [f.text for f in memory.canon] == ["<b>Ada</b>"]
        assert [e.text for e in memory.events] == ["Saw a comet"]
        assert [d.text for d in memory.days] == ["A quiet day"]
        assert [r.key for r in memory.side_characters] == ["Bo"]
        assert len(memory.signals) == 1 and memory.story is not None
        assert memory.changes
        with pytest.raises(NoSuchAgent):
            await agents.memory("nobody")
        await agents.nudge(HANDLE, "A storm hit the town.", "Testing", "antoine")
        all_steps = await agents.timeline(None, None, None)
        assert [s.record.step for s in all_steps] == ["nudge"]
        assert await agents.timeline(HANDLE, "nudge", NOW.date())
        assert not await agents.timeline(HANDLE, "plan", None)
        assert not await agents.timeline(HANDLE, None, datetime(2020, 1, 1).date())
        assert await agents.step_names() == ["nudge"]

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT kind, actor, reasoning FROM agent.decision_trace WHERE step = 'nudge'",
    ) == [("admin_action", "antoine", "Testing")]


def test_failed_checks_are_counted_per_agent(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        story, agents = stores(sessions)
        for step in ("canon_check", "canon_check", "plan"):
            await story.record_decision(
                DecisionRecord(persona_id=PID, step=step, at=NOW, output={})
            )
        assert (await agents.memory(HANDLE)).failed_checks == {"canon_check": 2}

    run_db(db, scenario)


def test_every_change_needs_a_reason_and_is_logged(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        story, agents = stores(sessions)
        [fact] = (await agents.memory(HANDLE)).canon
        [event] = (await agents.memory(HANDLE)).events
        with pytest.raises(AgentError):
            await agents.edit_canon(HANDLE, fact.id, "New", "  ", "antoine")
        with pytest.raises(AgentError):
            await agents.edit_canon(HANDLE, uuid4(), "New", "Wrong", "antoine")
        await agents.edit_canon(HANDLE, fact.id, "Ada Byron", "Wrong name", "antoine")
        await agents.delete(HANDLE, "event", event.id, "Never happened", "antoine")
        with pytest.raises(AgentError):
            await agents.delete(HANDLE, "event", event.id, "Again", "antoine")

        with pytest.raises(AgentError, match="schema"):
            await agents.rewrite_story(HANDLE, '{"outline": 1}', 1, "r", "antoine")
        new = '{"outline": [{"idea": "x"}]}'
        with pytest.raises(AgentError, match="changed"):
            await agents.rewrite_story(HANDLE, new, 0, "r", "antoine")
        await agents.rewrite_story(HANDLE, new, 1, "Better", "antoine")
        await agents.restore_story(HANDLE, 1, "Undo", "antoine")
        latest = await story.story_state(PID)
        assert latest is not None and latest.version == 3
        assert latest.state.outline == ()
        memory = await agents.memory(HANDLE)
        assert [f.text for f in memory.canon] == ["Ada Byron"]
        assert memory.events == []

    run_db(db, scenario)
    assert sorted(
        sql(db, "SELECT step FROM agent.decision_trace WHERE actor = 'antoine'")
    ) == [("delete_event",), ("edit_canon",), ("restore_story",), ("rewrite_story",)]


def test_the_pages_render_real_memory_and_escape_it(db: str) -> None:
    run_db(db, remember)
    engine = create_engine(db)
    _, agents = stores(create_sessions(engine))
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        agents=agents,
        admin_name="antoine",
    )
    auth = {"Authorization": f"Bearer {TOKEN}"}
    # One event loop for every request: the engine's connections belong to it.
    with TestClient(app, headers=auth, follow_redirects=False) as http:
        assert f"@{HANDLE}" in http.get("/agents").text
        page = http.get(f"/agents/{HANDLE}").text
        for text in ("Saw a comet", "A quiet day", "Bo", "comets", "version 1"):
            assert text in page
        assert "Not scored yet" in page
        sql(
            db,
            "INSERT INTO platform.genial_scores (persona_id, hour, score, exact, raw, "
            "reach, engagement, momentum, activity, viewers, weighted, this_week, "
            "last_week, active_days, excluded) VALUES (%s, %s, 42, 41.6, 44.1, 0.3, "
            "0.25, 0.5, 0.57, 31.2, 6.5, 9, 7, 4, %s)",
            PID,
            NOW,
            '{"owner_device": 3, "damped": 2}',
        )
        page = http.get(f"/agents/{HANDLE}").text
        for text in ("<strong>42</strong>", "41.60 exact", "31.2 viewers", "4 days"):
            assert text in page
        assert "damped 2, owner device 3" in page
        assert "&lt;b&gt;Ada" in page and "<b>Ada" not in page
        assert http.get("/agents/nobody").status_code == 404
        missing = http.post(f"/agents/{HANDLE}/nudge", data={"text": "Rain"})
        assert missing.status_code == 422 and "A reason is required" in missing.text
        done = http.post(
            f"/agents/{HANDLE}/nudge", data={"text": "Rain", "reason": "Test"}
        )
        assert (done.status_code, done.headers["location"]) == (
            303,
            f"/agents/{HANDLE}",
        )
        for path, data in (
            (
                f"/agents/{HANDLE}/story",
                {"base": "1", "state": '{"goal_progress": {"a": "b"}}'},
            ),
            (f"/agents/{HANDLE}/story/restore", {"version": "1"}),
        ):
            assert http.post(path, data=data | {"reason": "r"}).status_code == 303
        bad = http.post(f"/agents/{HANDLE}/story", data={"base": "3", "state": "no"})
        assert bad.status_code == 422
        assert http.get("/timeline?day=9999-12-31").status_code == 200
        timeline = http.get(f"/timeline?agent={HANDLE}&step=nudge&day=bad").text
        assert "nudge" in timeline and "antoine" in timeline
        anonymous = http.post(
            f"/agents/{HANDLE}/nudge",
            data={"text": "x", "reason": "y"},
            headers={"Authorization": "Bearer wrong"},
        )
        assert anonymous.status_code == 401


def test_deleting_an_agent_relationship_takes_the_public_copy_too(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        story, agents = stores(sessions)
        other = uuid4()
        sql(
            db,
            "INSERT INTO agent.personas (id, handle, status, archetype, data, "
            "schema_version) VALUES (%s, 'fact_orbit', 'active', 'embodied', '{}', 1)",
            other,
        )
        await story.save_relationship(
            PID,
            NewRelationship(
                kind="agent", key="fact_orbit", relation="friend", strength=0.5
            ),
            "test",
        )
        await PostgresPlatformClient(sessions).save_agent_relationship(
            PID, other, "friend", 0.5, True, ("Met",)
        )
        [mine] = (await agents.memory(HANDLE)).others
        await agents.delete(HANDLE, "relationship", mine.id, "Wrong", "antoine")
        assert (await agents.memory(HANDLE)).others == []

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.agent_relationships") == [(0,)]


def test_a_rewritten_story_still_depends_on_what_it_was_made_from(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        story, agents = stores(sessions)
        [signal] = (await agents.memory(HANDLE)).signals
        await story.save_story_state(
            PID, StoryState(), "reflection", "from a signal", (signal.id,)
        )
        text = '{"goal_progress": {"a": "b"}}'
        with pytest.raises(AgentError, match="no such field"):
            await agents.rewrite_story(HANDLE, '{"outlien": []}', 2, "r", "antoine")
        await agents.rewrite_story(HANDLE, text, 2, "A word", "antoine")
        await agents.delete(HANDLE, "signal", signal.id, "Wrong", "antoine")
        latest = await story.story_state(PID)
        assert latest is not None and latest.version == 3 and latest.stale
        for version in (2, 3):
            with pytest.raises(AgentError, match="can't come back"):
                await agents.restore_story(HANDLE, version, "Undo", "antoine")
        # A post published on the stale story saves a copy that isn't marked stale.
        await story.save_story_state(
            PID, latest.state, "post_published", "copy", latest.sources
        )
        with pytest.raises(AgentError, match="can't come back"):
            await agents.restore_story(HANDLE, 4, "Undo", "antoine")
        # A copy without sources, made after a stale version, is refused too.
        await story.save_story_state(PID, StoryState(), "old", "copy")
        with pytest.raises(AgentError, match="can't come back"):
            await agents.restore_story(HANDLE, 5, "Undo", "antoine")
        await agents.restore_story(HANDLE, 1, "Before it", "antoine")

    run_db(db, scenario)


def test_a_pause_is_recorded_logged_once_and_lifted(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        with pytest.raises(AgentError):
            await agents.pause(HANDLE, " ", "antoine")
        await agents.pause(HANDLE, "Too chatty", "antoine")
        await agents.pause(HANDLE, "Another reason", "antoine")
        memory = await agents.memory(HANDLE)
        assert memory.pause is not None and memory.pause.reason == "Too chatty"
        assert [a.paused for a in await agents.agents()] == [True]
        assert await paused_personas(sessions) == {PID}
        # `personas sync` replaces the persona: the pause stays.
        await PostgresPersonaRepository(sessions).upsert(EMBODIED)
        assert await paused_personas(sessions) == {PID}
        assert await agents.resume(HANDLE, "Better now", "antoine") == "active"
        await agents.resume(HANDLE, "Again", "antoine")
        assert await paused_personas(sessions) == frozenset()

    run_db(db, scenario)
    assert sql(
        db, "SELECT step FROM agent.decision_trace WHERE actor = 'antoine' ORDER BY id"
    ) == [("pause",), ("resume",)]


def test_an_archived_genial_shows_as_archived_and_cannot_be_resumed(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        await agents.pause(HANDLE, "Too chatty", "antoine")
        await set_archived(sessions, [HANDLE], "Moving on", "antoine")
        assert [a.archived for a in await agents.agents()] == [True]
        with pytest.raises(AgentError, match="archived"):
            await agents.resume(HANDLE, "Better now", "antoine")
        assert await paused_personas(sessions) == {PID}  # still paused
        await clear_archived(sessions, [HANDLE])
        assert await agents.resume(HANDLE, "Better now", "antoine") == "active"

    run_db(db, scenario)


class Switch:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.fail = False

    async def pause(self, handle: str) -> None:
        if self.fail:
            raise SignalFailed("down")
        self.calls.append(("pause", handle))

    async def resume(self, handle: str, status: str) -> None:
        self.calls.append(("resume", handle, status))


def test_the_agent_page_pauses_and_resumes(db: str) -> None:
    run_db(db, remember)
    engine = create_engine(db)
    _, agents = stores(create_sessions(engine))
    switch = Switch()
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        agents=agents,
        schedules=switch,
    )
    auth = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, headers=auth, follow_redirects=False) as http:
        switch.fail = True
        failed = http.post(f"/agents/{HANDLE}/pause", data={"reason": "Stop"})
        assert failed.status_code == 422 and "pause is recorded" in failed.text
        assert "Paused" in failed.text
        switch.fail = False
        assert (
            http.post(f"/agents/{HANDLE}/pause", data={"reason": "Stop"}).status_code
            == 303
        )
        done = http.post(f"/agents/{HANDLE}/resume", data={"reason": "Go"})
        assert done.status_code == 303
    assert switch.calls == [("pause", HANDLE), ("resume", HANDLE, "active")]


# --- Grants: the alpha has no purchases, the team gives plans and Sparks ---


def owned(db: str) -> str:
    """The persona is a spawned genial of a user, public."""
    user = str(uuid4())
    sql(db, "INSERT INTO platform.users (id, username) VALUES (%s, 'sam')", user)
    sql(db, "UPDATE agent.personas SET owner_user_id = %s", user)
    return user


def test_the_team_grants_a_plan_and_sparks_with_a_reason(db: str) -> None:
    run_db(db, remember)
    user = owned(db)

    async def scenario(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        memory = await agents.memory(HANDLE)
        assert memory.grants is not None
        assert (memory.grants.owner, memory.grants.sparks, memory.grants.plan) == (
            "sam",
            0,
            None,
        )
        await agents.grant_plan(HANDLE, "star", 30, "A tester", "antoine")
        await agents.grant_sparks(HANDLE, 50, "A tester", "antoine")
        grants = (await agents.memory(HANDLE)).grants
        assert grants is not None and (grants.sparks, grants.plan) == (50, "star")
        assert grants.plan_until == NOW + timedelta(days=30)
        # A plan replaces the one that runs: only the new lines are running.
        later = NOW + timedelta(days=1)
        story = PostgresStoryStore(sessions, FakeEmbedder())
        tomorrow = PostgresAgentStore(sessions, story, clock=lambda: later)
        await tomorrow.grant_plan(HANDLE, "alive", 7, "Smaller", "antoine")
        grants = (await tomorrow.memory(HANDLE)).grants
        assert grants is not None and grants.plan == "alive"
        assert grants.plan_until == later + timedelta(days=7)
        # The same instant again: the line that never ran is replaced, not ended.
        await tomorrow.grant_plan(HANDLE, "superstar", 7, "Bigger", "antoine")

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT kind, per_week, source, source_ref, valid_until > %s FROM "
        "platform.genial_entitlements ORDER BY source_ref, kind",
        NOW + timedelta(days=1),
    ) == [
        # Star ended when the next plan started; alive began the same instant as
        # superstar, so it never ran and is gone.
        ("photo", 7, "plan", "star", False),
        ("video", 3, "plan", "star", False),
        ("photo", 7, "plan", "superstar", True),
        ("video", 7, "plan", "superstar", True),
    ]
    assert sql(db, "SELECT delta, reason, ref FROM platform.sparks_ledger") == [
        (50, "grant", "A tester (by antoine)")
    ]
    assert sql(
        db,
        "SELECT step, actor, reasoning FROM agent.decision_trace "
        "WHERE step LIKE 'grant_%' ORDER BY step, reasoning",
    ) == [
        ("grant_plan", "antoine", "A tester"),
        ("grant_plan", "antoine", "Bigger"),
        ("grant_plan", "antoine", "Smaller"),
        ("grant_sparks", "antoine", "A tester"),
    ]
    assert user


def test_a_grant_needs_a_reason_an_owner_and_sensible_numbers(db: str) -> None:
    run_db(db, remember)

    async def scenario(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        assert (await agents.memory(HANDLE)).grants is None
        with pytest.raises(AgentError, match="no owner"):
            await agents.grant_sparks(HANDLE, 5, "Why", "antoine")
        with pytest.raises(AgentError, match="no owner"):
            await agents.grant_plan(HANDLE, "star", 30, "Why", "antoine")

    run_db(db, scenario)
    owned(db)

    async def after(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        for call in (
            agents.grant_sparks(HANDLE, 5, " ", "antoine"),
            agents.grant_sparks(HANDLE, 0, "Why", "antoine"),
            agents.grant_sparks(HANDLE, 1001, "Why", "antoine"),
            agents.grant_plan(HANDLE, "gold", 30, "Why", "antoine"),
            agents.grant_plan(HANDLE, "star", 0, "Why", "antoine"),
            agents.grant_plan(HANDLE, "star", 91, "Why", "antoine"),
        ):
            with pytest.raises(AgentError):
                await call

    run_db(db, after)
    assert sql(db, "SELECT count(*) FROM platform.sparks_ledger") == [(0,)]
    assert sql(db, "SELECT count(*) FROM platform.genial_entitlements") == [(0,)]


def test_a_plan_waits_for_a_genial_that_is_public(db: str) -> None:
    run_db(db, remember)
    owned(db)
    sql(db, "UPDATE agent.personas SET published_at = NULL")

    async def scenario(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        memory = await agents.memory(HANDLE)
        assert memory.grants is not None and not memory.grants.live
        with pytest.raises(AgentError, match="intro"):
            await agents.grant_plan(HANDLE, "star", 30, "Why", "antoine")
        await agents.grant_sparks(HANDLE, 5, "Why", "antoine")  # Sparks are the owner's

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.genial_entitlements") == [(0,)]


def test_the_grant_forms_work_once_and_escape(db: str) -> None:
    run_db(db, remember)
    owned(db)
    engine = create_engine(db)
    _, agents = stores(create_sessions(engine))
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        agents=agents,
        admin_name="antoine",
    )
    auth = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app, headers=auth, follow_redirects=False) as http:
        page = http.get(f"/agents/{HANDLE}").text
        assert "Give Sparks to @sam" in page and "Start this plan now" in page
        once = str(uuid4())
        sparks = {"amount": "20", "once": once, "reason": "Welcome"}
        missing = http.post(f"/agents/{HANDLE}/grant/sparks", data={"amount": "20"})
        assert missing.status_code == 422 and "A reason is required" in missing.text
        for _ in range(2):  # a double click
            done = http.post(f"/agents/{HANDLE}/grant/sparks", data=sparks)
            assert (done.status_code, done.headers["location"]) == (
                303,
                f"/agents/{HANDLE}",
            )
        plan = http.post(
            f"/agents/{HANDLE}/grant/plan",
            data={"plan": "active", "days": "30", "reason": "Welcome"},
        )
        assert plan.status_code == 303
        bad = http.post(
            f"/agents/{HANDLE}/grant/plan",
            data={"plan": "gold", "days": "30", "reason": "Welcome"},
        )
        assert bad.status_code == 422 and "The plans are" in bad.text
        page = http.get(f"/agents/{HANDLE}").text
        assert "Sparks: 20" in page and "Plan: active" in page
        unauthorised = http.post(
            f"/agents/{HANDLE}/grant/sparks",
            data=sparks,
            headers={"Authorization": "Bearer wrong"},
        )
        assert unauthorised.status_code == 401
        assert http.post("/agents/nobody/grant/sparks", data=sparks).status_code == 404
    assert sql(db, "SELECT sum(delta) FROM platform.sparks_ledger") == [(20,)]
