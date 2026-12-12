"""The Genials page flags a genial with no post for N days, and only flags: pausing is a
click (nothing is paused on its own)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.agents import PostgresAgentStore
from genai_social.admin.app import create_app
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.pauses import paused_personas
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.personas.archive import set_archived
from tests.factories import renamed
from tests.helpers import EMBODIED
from tests.integration.db import run_db, sql
from tests.integration.test_admin_agents import Switch
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
LONG_AGO = NOW - timedelta(days=30)
GENIALS = {
    name: renamed(EMBODIED, f"{name}_one", id=uuid4())
    for name in ("busy", "idle", "never", "paused", "archived")
}
IDLE, NEVER = GENIALS["idle"].core.handle, GENIALS["never"].core.handle


def post(db: str, genial: str, published: datetime) -> None:
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
        "media_uri, hashtags, status, published_at) VALUES "
        "(%s, %s, 'image', 't', 'c', %s, %s, 'published', %s)",
        uuid4(),
        GENIALS[genial].core.id,
        f"fake://{uuid4()}",
        [],
        published,
    )


def world(db: str) -> None:
    async def setup(sessions: Sessions) -> None:
        repository = PostgresPersonaRepository(sessions)
        for persona in GENIALS.values():
            await repository.upsert(persona)
        await set_archived(sessions, [GENIALS["archived"].core.handle], "r", "me")

    run_db(db, setup)
    sql(db, "UPDATE agent.personas SET created_at = %s", LONG_AGO)
    post(db, "busy", NOW - timedelta(days=1))
    post(db, "idle", NOW - timedelta(days=5))
    post(db, "idle", NOW - timedelta(days=20))  # only the latest counts
    post(db, "paused", NOW - timedelta(days=9))
    post(db, "archived", NOW - timedelta(days=9))
    sql(
        db,
        "INSERT INTO agent.persona_pauses (persona_id, reason, paused_by) "
        "VALUES (%s, 'r', 'me')",
        GENIALS["paused"].core.id,
    )


def app_for(db: str, days: int = 3) -> tuple[TestClient, Switch]:
    engine = create_engine(db)
    sessions = create_sessions(engine)
    store = PostgresStoryStore(sessions, FakeEmbedder())
    switch = Switch()
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        agents=PostgresAgentStore(sessions, store, clock=lambda: NOW),
        schedules=switch,
        inactivity_days=days,
    )
    http = TestClient(
        app, headers={"Authorization": f"Bearer {TOKEN}"}, follow_redirects=False
    )
    return http, switch


def rows(html: str) -> dict[str, str]:
    """handle -> its table row."""
    found = {}
    for row in html.split("<tr>")[1:]:
        for genial in GENIALS.values():
            if f"@{genial.core.handle}</a>" in row:
                found[genial.core.handle] = row
    return found


def test_only_an_active_genial_with_no_recent_post_is_flagged(db: str) -> None:
    world(db)
    http, _ = app_for(db)
    with http:
        page = http.get("/agents").text
    shown = rows(page)
    flagged = {h for h, row in shown.items() if "No post for" in row}
    # idle: 5 days; never: no post and made 30 days ago. Not the busy one (1 day), not a
    # paused or an archived genial (already stopped).
    assert flagged == {IDLE, NEVER}
    assert "No post for 5 days" in shown[IDLE]
    assert "No post for 30 days" in shown[NEVER]
    assert "none yet" in shown[NEVER]
    assert "after 3 days without a post" in page


def test_the_threshold_is_configurable(db: str) -> None:
    world(db)
    for days, expected in ((2, 2), (6, 1), (31, 0)):
        http, _ = app_for(db, days)
        with http:
            page = http.get("/agents").text
        assert page.count('state close">No post for') == expected, days


def test_a_flag_pauses_nothing_and_its_button_is_a_manual_pause(db: str) -> None:
    world(db)
    http, switch = app_for(db)
    with http:
        page = http.get("/agents").text
        assert switch.calls == []  # looking at the flags pauses nothing

        async def paused() -> frozenset:  # type: ignore[type-arg]
            return await paused_personas(create_sessions(create_engine(db)))

        import asyncio

        assert asyncio.run(paused()) == {GENIALS["paused"].core.id}
        idle = IDLE
        row = rows(page)[idle]
        assert f'action="/agents/{idle}/pause"' in row
        assert "No post for 5 days (inactivity flag)" in row
        done = http.post(
            f"/agents/{idle}/pause",
            data={"reason": "No post for 5 days (inactivity flag)"},
        )
        assert done.status_code in (200, 303)
        assert switch.calls == [("pause", idle)]
        # Paused by the click: no longer flagged.
        assert "No post for" not in rows(http.get("/agents").text)[idle]
