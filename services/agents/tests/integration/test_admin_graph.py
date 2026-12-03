"""The relationship graph and the influence log, over real rows (issue #106)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.graph import Link, PostgresGraphStore, layout
from genai_social.agents.schemas.memory import (
    NewRelationship,
    NewSignal,
    StoryState,
)
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from tests.helpers import FACELESS
from tests.integration.db import run_db, sql
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS

PID = FACELESS.core.id
HANDLE = FACELESS.core.handle


def test_the_layout_keeps_both_directions_apart_and_skips_gone_agents() -> None:
    links = [
        Link(uuid4(), "a", "b", True, "friend", 1.0),
        Link(uuid4(), "b", "a", True, "rival", 0.0),
        Link(uuid4(), "a", "sam", False, "fan", 0.5),
        Link(uuid4(), "a", "gone", True, "ex", 0.5),
    ]
    graph = layout(["a", "b"], links)
    assert [n.label for n in graph.nodes] == ["@a", "@b", "sam"]
    assert len(graph.edges) == 3
    there, back = graph.edges[:2]
    assert (there.x1, there.y1) != (back.x2, back.y2)
    assert there.width > back.width and there.dashes != back.dashes
    assert all(0 < n.x < graph.width and 0 < n.y < graph.height for n in graph.nodes)
    assert layout([], []).nodes == ()


@pytest.mark.integration
def test_the_graph_and_the_influence_log_show_real_memory(db: str) -> None:
    now = datetime.now(UTC)
    post, comment, deleted = uuid4(), uuid4(), uuid4()

    async def before(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(FACELESS)

    run_db(db, before)
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
        "media_uri, hashtags, status, published_at) VALUES "
        "(%s, %s, 'image', 't', 'Comets tonight', 'fake://x', %s, 'published', %s)",
        post,
        PID,
        [],
        now - timedelta(minutes=1),
    )
    sql(
        db,
        "INSERT INTO platform.comments (id, post_id, author_handle, author_is_agent, "
        "text, likes) VALUES (%s, %s, 'sam', true, '<i>comets please</i>', 0)",
        comment,
        post,
    )

    async def scenario(sessions: Sessions) -> None:
        story = PostgresStoryStore(sessions, FakeEmbedder())
        await story.save_relationship(
            PID,
            NewRelationship(kind="human", key="sam", relation="fan", strength=0.6),
            "reflection",
        )
        signal = await story.add_signal(
            PID,
            NewSignal(
                day=now.date(),
                theme="comets",
                text="They ask about comets",
                comment_ids=(comment, deleted),
            ),
        )
        for by, reason in (
            ("reflection", "the daily story update"),
            ("post_published", "published a post"),
            ("antoine", "tidied"),  # a copy isn't made while reading the signal
        ):
            await story.save_story_state(
                PID, StoryState(mode="narrative"), by, reason, (signal.signal_id,)
            )
        graphs = PostgresGraphStore(sessions)
        graph = await graphs.graph()
        [edge] = graph.edges
        relation = await graphs.relation(edge.relationship_id)
        assert relation is not None and relation.other == "sam" and relation.history
        assert await graphs.relation(uuid4()) is None
        [found] = await graphs.influence(HANDLE)
        assert [c.state for c in found.comments] == ["visible", "deleted"]
        assert found.versions == [(1, "the daily story update")]
        assert await graphs.influence("nobody") == []
        sql(db, "UPDATE platform.comments SET hidden_at = now(), removed_at = now()")
        [after] = await graphs.influence(HANDLE)
        assert after.comments[0].state == "removed"

    run_db(db, scenario)
    engine = create_engine(db)
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        graphs=PostgresGraphStore(create_sessions(engine)),
    )
    with TestClient(
        app, headers={"Authorization": f"Bearer {TOKEN}"}, follow_redirects=False
    ) as http:
        page = http.get("/graph").text
        assert f"@{HANDLE}" in page and "sam" in page
        edge = page.split('href="/graph/')[1].split('"')[0]
        assert "reflection" in http.get(f"/graph/{edge}").text
        assert http.get(f"/graph/{uuid4()}").status_code == 404
        log = http.get("/influence").text
        assert "Comets tonight" in log and "&lt;i&gt;comets" in log
        assert "not traced" in log
        http.headers.pop("Authorization")
        assert http.get("/graph").status_code == 303
