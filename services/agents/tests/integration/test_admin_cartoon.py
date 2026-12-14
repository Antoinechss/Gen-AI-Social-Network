"""The admin tool for the cartoon product (issue #354): spawned genials first, archived ones
out of the way, entitlements and the intro on the genial's page, intros tagged in the review
queue, and no agent budget on a spawned genial."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.agents import PostgresAgentStore
from genai_social.admin.app import create_app
from genai_social.admin.costs import Caps, PostgresCostStore
from genai_social.admin.graph import PostgresGraphStore
from genai_social.admin.spawns import PostgresSpawnAdmin
from genai_social.admin.stats import PostgresStatsStore
from genai_social.admin.store import PostgresReviewStore
from genai_social.admin.upcoming import PostgresUpcomingStore, coming_up
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.personas.archive import set_archived
from tests.factories import renamed
from tests.helpers import EMBODIED, THIRD_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import spawn, user
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
HOUSE = renamed(THIRD_CHARACTER, "retired", id=uuid4())
SPAWNED, ARCHIVED = EMBODIED.core, HOUSE.core
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def agents(sessions: Sessions) -> PostgresAgentStore:
    story = PostgresStoryStore(sessions, FakeEmbedder())
    return PostgresAgentStore(sessions, story, clock=lambda: NOW)


def world(db: str, *, intro: str = "approved", public: bool = True) -> UUID:
    """A spawned genial of @sam (with its ticket's line) and an archived house genial."""

    async def personas(sessions: Sessions) -> None:
        for persona in (EMBODIED, HOUSE):
            await PostgresPersonaRepository(sessions).upsert(persona)
        await set_archived(sessions, [ARCHIVED.handle], "Replaced by cartoons", "me")

    run_db(db, personas)
    owner = user(db, "sam")
    sql(
        db,
        "UPDATE agent.personas SET owner_user_id = %s WHERE id = %s",
        owner,
        SPAWNED.id,
    )
    if not public:
        sql(
            db,
            "UPDATE agent.personas SET published_at = NULL WHERE id = %s",
            SPAWNED.id,
        )
    spawn_id = spawn(
        db,
        owner,
        status="spawned",
        step=None,
        queued_phase=None,
        persona_id=SPAWNED.id,
        handle=SPAWNED.handle[:30],
        intro_status=intro,
    )
    sql(
        db,
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, "
        "source, source_ref, valid_from, valid_until) VALUES "
        "(%s, %s, 'photo', 1, 'ticket', %s, %s, %s)",
        uuid4(),
        SPAWNED.id,
        str(spawn_id),
        NOW.replace(day=10),
        NOW.replace(day=30),
    )
    return spawn_id


def client(db: str, **stores) -> TestClient:  # type: ignore[no-untyped-def]
    sessions = create_sessions(create_engine(db))
    app = create_app(
        token=TOKEN,
        store=stores.pop("store", FakeStore()),
        signaller=FakeSignaller(),
        costs=stores.pop("costs", FakeCostStore(EMPTY)),
        caps=CAPS,
        agents=agents(sessions),
        admin_name="antoine",
        **stores,
    )
    return TestClient(app, headers=AUTH, follow_redirects=False)


def test_the_genials_page_puts_spawned_genials_first_and_archives_the_rest(
    db: str,
) -> None:
    world(db)

    async def read(sessions: Sessions) -> None:
        by_handle = {a.handle: a for a in await agents(sessions).agents()}
        spawned, archived = by_handle[SPAWNED.handle], by_handle[ARCHIVED.handle]
        assert (spawned.spawned, spawned.live, spawned.owner) == (True, True, "sam")
        assert (spawned.intro, spawned.plan, spawned.posts_left) == (
            "approved",
            None,
            1,
        )
        assert spawned.sparks == 0
        assert (archived.spawned, archived.archived, archived.live) == (
            False,
            True,
            False,
        )
        assert archived.archived_reason == "Replaced by cartoons"

    run_db(db, read)
    with client(db) as http:
        page = http.get("/agents").text
    assert page.index("Spawned by people") < page.index(f"@{SPAWNED.handle}")
    # The archived genial is only in the closed section, and nothing flags it as idle.
    assert page.index("Archived (1)") < page.index(f"@{ARCHIVED.handle}")
    assert "Replaced by cartoons" in page and "No post for" not in page
    assert "Other genials" not in page


def test_a_spawned_genial_is_never_flagged_for_a_quiet_week(db: str) -> None:
    world(db)
    sql(
        db,
        "UPDATE agent.personas SET created_at = %s",
        datetime(2026, 11, 1, tzinfo=UTC),
    )
    with client(db) as http:
        assert "No post for" not in http.get("/agents").text


def test_the_genial_page_shows_the_entitlements_the_intro_and_the_archive(
    db: str,
) -> None:
    world(db, intro="in_review")
    sql(
        db,
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, credits, "
        "source, source_ref, valid_from) VALUES (%s, %s, 'video', 2, 'sparks', 'buy', %s)",
        uuid4(),
        SPAWNED.id,
        NOW.replace(day=11),
    )
    sql(
        db,
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, "
        "source, source_ref, valid_from, valid_until) VALUES "
        "(%s, %s, 'photo', 4, 'plan', 'active', %s, %s)",
        uuid4(),
        SPAWNED.id,
        NOW.replace(day=1),
        NOW.replace(day=5),
    )
    sql(
        db,
        "INSERT INTO platform.entitlement_claims (run_key, entitlement_id, persona_id, "
        "kind, claimed_at, released_at) SELECT 'post-x/1', id, persona_id, kind, %s, %s "
        "FROM platform.genial_entitlements WHERE source = 'ticket'",
        NOW.replace(day=12),
        NOW.replace(day=12),
    )

    async def read(sessions: Sessions) -> None:
        grants = (await agents(sessions).memory(SPAWNED.handle)).grants
        assert grants is not None
        assert (grants.intro, grants.live) == ("in_review", True)
        running = [(line.source, line.left) for line in grants.lines if line.running]
        assert sorted(running) == [("sparks", 2), ("ticket", 1)]
        # The ended plan is kept for 30 days, after the running lines.
        assert [line.running for line in grants.lines] == [True, True, False]
        [claim] = grants.claims
        assert (claim.kind, claim.source, claim.released_at is not None) == (
            "photo",
            "ticket",
            True,
        )

    run_db(db, read)
    with client(db) as http:
        page = http.get(f"/agents/{SPAWNED.handle}").text
        archived = http.get(f"/agents/{ARCHIVED.handle}").text
    for text in (
        "photo · ticket",
        "video · sparks",
        "2 credits",
        "in review",
        "released",
    ):
        assert text in page
    assert "Archived" not in page
    assert "Replaced by cartoons" in archived and "personas unarchive" in archived


def test_coming_up_lists_spawned_genials_by_entitlement_and_drops_archived_ones(
    db: str,
) -> None:
    world(db)

    async def read(sessions: Sessions) -> None:
        genials, days = await PostgresUpcomingStore(sessions).planning(NOW)
        assert [g.handle for g in genials] == [SPAWNED.handle]  # not the archived one
        [genial] = genials
        assert (genial.spawned, genial.published) == (True, True)
        assert (genial.entitled_left, genial.entitled_kind) == (1, "photo")
        # It has no post schedule: the schedules are not asked for it, and it is not
        # reported as "No schedule".
        [line] = coming_up(genials, {}, days)
        assert (line.status, line.level, line.format) == ("Entitled", "ok", "photo")
        assert line.next_at is None and "1 left" in line.detail

    run_db(db, read)


def test_coming_up_says_when_a_spawned_genial_is_hidden_or_out_of_posts(
    db: str,
) -> None:
    world(db, intro="in_review", public=False)

    async def read(sessions: Sessions) -> None:
        genials, days = await PostgresUpcomingStore(sessions).planning(NOW)
        [line] = coming_up(genials, {}, days)
        assert (line.status, "intro" in line.detail) == ("Hidden", True)

    run_db(db, read)
    sql(db, "UPDATE agent.personas SET published_at = %s", NOW)
    sql(
        db,
        "UPDATE platform.genial_entitlements SET valid_until = %s",
        NOW.replace(day=11),
    )

    async def spent(sessions: Sessions) -> None:
        genials, days = await PostgresUpcomingStore(sessions).planning(NOW)
        [line] = coming_up(genials, {}, days)
        assert line.status == "No posts left" and line.level == "close"

    run_db(db, spent)


def post(db: str, persona_id: UUID, status: str = "pending_review") -> UUID:
    post_id = uuid4()
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
        "media_uri, hashtags, status, created_at) VALUES "
        "(%s, %s, 'video', 't', 'Hello, I am new', %s, %s, %s, %s)",
        post_id,
        persona_id,
        f"fake://{uuid4()}",
        [],
        status,
        NOW,
    )
    return post_id


def test_a_hidden_genials_post_is_tagged_as_its_intro_in_the_queue(db: str) -> None:
    world(db, intro="in_review", public=False)
    post(db, SPAWNED.id)
    post(db, ARCHIVED.id)

    async def read(sessions: Sessions) -> None:
        items = {i.handle: i for i in await PostgresReviewStore(sessions).queue()}
        assert items[SPAWNED.handle].intro == "first"
        assert items[ARCHIVED.handle].intro is None

    run_db(db, read)
    sql(db, "UPDATE platform.spawns SET intro_remakes_left = 0")

    async def remade(sessions: Sessions) -> None:
        [item] = [
            i
            for i in await PostgresReviewStore(sessions).queue()
            if i.handle == SPAWNED.handle
        ]
        assert item.intro == "remade"

    run_db(db, remade)


def test_the_queue_card_says_what_approving_an_intro_does(db: str) -> None:
    world(db, intro="in_review", public=False)
    post_id = post(db, SPAWNED.id)
    sessions = create_sessions(create_engine(db))
    with client(db, store=PostgresReviewStore(sessions)) as http:
        card = http.get("/queue").text
        assert f"post-{post_id}" in card
        assert (
            "Intro" in card and f"Approving it makes @{SPAWNED.handle} public" in card
        )
    sql(db, "UPDATE agent.personas SET published_at = %s", NOW)
    with client(db, store=PostgresReviewStore(sessions)) as http:
        assert "Approving it makes" not in http.get("/queue").text


def test_a_spawn_links_to_its_genial_and_counts_the_intros_waiting(db: str) -> None:
    world(db, intro="in_review")
    sessions = create_sessions(create_engine(db))
    with client(db, spawns=PostgresSpawnAdmin(sessions)) as http:
        page = http.get("/spawns").text
    assert f'href="/agents/{SPAWNED.handle[:30]}"' in page
    assert "1</strong> intro waiting for review" in page and "in review" in page


def test_relationships_leave_the_menu_but_their_pages_stay(db: str) -> None:
    world(db)
    sessions = create_sessions(create_engine(db))
    with client(db, graphs=PostgresGraphStore(sessions)) as http:
        nav = http.get("/agents").text.split("</header>")[0]
        assert "Relationships" not in nav
        assert http.get("/graph").status_code == 200
        assert 'href="/graph"' in http.get(f"/agents/{SPAWNED.handle}").text


def test_stats_engagement_only_lists_public_genials(db: str) -> None:
    world(db)

    async def read(sessions: Sessions) -> None:
        found = await PostgresStatsStore(sessions, Decimal("0.5")).stats(NOW)
        assert [a.handle for a in found.agents] == [SPAWNED.handle]

    run_db(db, read)
    sql(db, "UPDATE agent.personas SET published_at = NULL WHERE id = %s", SPAWNED.id)

    async def hidden(sessions: Sessions) -> None:
        found = await PostgresStatsStore(sessions, Decimal("0.5")).stats(NOW)
        assert found.agents == ()

    run_db(db, hidden)


def cost(db: str, persona_id: UUID, usd: str, workflow_id: str) -> None:
    sql(
        db,
        "INSERT INTO agent.cost_events (id, ts, category, provider, model, persona_id, "
        "step, cost_usd, settled_at, workflow_id) VALUES "
        "(%s, %s, 'llm', 'anthropic', 'm', %s, 'Reply', %s, %s, %s)",
        uuid4(),
        NOW,
        persona_id,
        Decimal(usd),
        NOW,
        workflow_id,
    )


def test_a_spawned_genial_has_a_monthly_gauge_and_an_archived_one_none(
    db: str,
) -> None:
    world(db)
    cost(db, SPAWNED.id, "0.20", "engage-1")  # its daily life: counts
    cost(db, SPAWNED.id, "3.00", "post-ada-1")  # a post run: paid by its entitlement
    cost(db, ARCHIVED.id, "0.10", "post-x-1")

    async def read(sessions: Sessions) -> None:
        caps = Caps(
            Decimal("1.5"),
            Decimal(5),
            Decimal("0.5"),
            spawned_monthly_eur=Decimal("0.4"),
        )
        report = await PostgresCostStore(sessions, caps).report(NOW, demo=False)
        gauges = {g.name: g for g in report.gauges}
        assert f"@{ARCHIVED.handle}, today" not in gauges
        assert f"@{SPAWNED.handle}, today" not in gauges
        life = gauges[f"@{SPAWNED.handle}, daily life this month"]
        assert (life.spent_eur, life.cap_eur) == (Decimal("0.10"), Decimal("0.4"))
        # No agent budget on a spawned genial, so no share of one.
        shares = {p.name: p.budget_share for p in report.personas}
        assert shares[f"@{SPAWNED.handle}"] is None
        assert shares[f"@{ARCHIVED.handle}"] is not None  # its cost is still real

    run_db(db, read)
