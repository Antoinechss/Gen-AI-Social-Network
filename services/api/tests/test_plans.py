"""Plans, Sparks and extra posts (contract 0.18.0): simulated purchases that write the rows
the agents' entitlements read (ADR 0043), and the allowance My genials shows."""

import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.moderation.fake import FakeClassifier
from platform_api.moderation.verdict import Verdict
from platform_api.queries.plans import COSTS, PACKS, PLANS
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.world import Account, Agent, World

pytestmark = pytest.mark.integration


@pytest.fixture
def judge() -> FakeClassifier:
    return FakeClassifier()


@pytest.fixture
def http(settings: Settings, judge: FakeClassifier) -> Iterator[TestClient]:
    with TestClient(create_app(settings, classifier=judge)) as client:
        yield client


def genial(
    world: World, owner: Account, handle: str = "mochi_tea", live: bool = True
) -> UUID:
    """A spawned genial of `owner`, public unless `live` is False."""
    persona = world.agent(handle)
    world.sql(
        "UPDATE agent.personas SET owner_user_id = %s, published_at = %s WHERE id = %s "
        "RETURNING 1",
        owner.id,
        datetime.now(UTC) - timedelta(days=1) if live else None,
        persona.id,
    )
    return persona.id


def allowance(api: ContractClient, owner: Account, handle: str = "mochi_tea") -> Any:
    [mine] = [
        g for g in api.get("/me/genials", owner.token)["items"] if g["handle"] == handle
    ]
    return mine["allowance"]


def buy(api: ContractClient, owner: Account, pack: str, **kwargs: Any) -> Any:
    return api.post("/me/sparks/purchases", owner.token, json={"pack": pack}, **kwargs)


def lines(world: World, persona: UUID) -> list[tuple[Any, ...]]:
    return world.sql(
        "SELECT kind, per_week, credits, source, source_ref, valid_until IS NULL "
        "FROM platform.genial_entitlements WHERE persona_id = %s "
        "ORDER BY source, kind, source_ref",
        persona,
    )


# --- Sparks ---


def test_a_new_account_has_no_sparks(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    assert api.get("/me/sparks", sam.token) == {"balance": 0, "purchases_enabled": True}


def test_an_anonymous_device_needs_an_account(
    api: ContractClient, world: World
) -> None:
    device = world.device()
    assert api.get("/me/sparks", device, status=403)["code"] == "sign_in_required"
    api.post("/me/sparks/purchases", device, json={"pack": "sparks-10"}, status=403)


def test_packs_add_up(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    assert buy(api, sam, "sparks-10") == {"balance": 10, "purchases_enabled": True}
    assert buy(api, sam, "sparks-65") == {"balance": 75, "purchases_enabled": True}
    assert api.get("/me/sparks", sam.token) == {
        "balance": 75,
        "purchases_enabled": True,
    }
    assert PACKS == {"sparks-10": 10, "sparks-35": 35, "sparks-65": 65}


def test_an_unknown_pack_is_refused(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    buy(api, sam, "sparks-1000", status=422)
    assert api.get("/me/sparks", sam.token) == {"balance": 0, "purchases_enabled": True}


def test_the_same_key_buys_once(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    key = {"Idempotency-Key": str(uuid4())}
    assert buy(api, sam, "sparks-10", headers=key) == {
        "balance": 10,
        "purchases_enabled": True,
    }
    assert buy(api, sam, "sparks-10", headers=key) == {
        "balance": 10,
        "purchases_enabled": True,
    }
    assert buy(api, sam, "sparks-10", headers={"Idempotency-Key": str(uuid4())}) == {
        "balance": 20,
        "purchases_enabled": True,
    }


def test_sparks_are_each_persons_own(api: ContractClient, world: World) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    buy(api, sam, "sparks-35")
    assert api.get("/me/sparks", ana.token) == {"balance": 0, "purchases_enabled": True}


# --- Plans ---


def test_a_genial_starts_with_no_plan(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    genial(world, sam)
    assert allowance(api, sam) == {
        "plan": None,
        "ticket": None,
        "photos_left": 0,
        "videos_left": 0,
        "extra_photos": 0,
        "extra_videos": 0,
    }


@pytest.mark.parametrize("plan", sorted(PLANS))
def test_a_plan_writes_one_weekly_line_per_kind(
    api: ContractClient, world: World, plan: str
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    got = api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": plan})

    weekly = PLANS[plan]
    assert got["plan"]["name"] == plan
    until = datetime.fromisoformat(got["plan"]["valid_until"])
    assert (
        timedelta(days=29, hours=23) < until - datetime.now(UTC) <= timedelta(days=30)
    )
    assert (got["photos_left"], got["videos_left"]) == (
        weekly["photo"],
        weekly.get("video", 0),
    )
    assert lines(world, persona) == [
        (kind, count, None, "plan", plan, False)
        for kind, count in sorted(weekly.items())
    ]
    assert allowance(api, sam) == got


def test_the_same_plan_again_changes_nothing(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "active"})
    before = lines(world, persona)
    api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "active"})
    assert lines(world, persona) == before


def test_another_plan_ends_the_running_one(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "superstar"})
    got = api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "alive"})

    assert got["plan"]["name"] == "alive"
    assert (got["photos_left"], got["videos_left"]) == (2, 0)
    running = world.sql(
        "SELECT source_ref, kind FROM platform.genial_entitlements "
        "WHERE persona_id = %s AND valid_until > valid_from + interval '29 days' "
        "ORDER BY kind",  # an ended line lasted seconds: no clock but the rows' own
        persona,
    )
    assert running == [("alive", "photo")]
    ended = world.count("genial_entitlements", "persona_id = %s", persona)
    assert ended == 3  # the 2 of superstar, ended, and alive's


def test_posts_already_made_this_week_are_not_left(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "active"})
    [(line,)] = world.sql(
        "SELECT id FROM platform.genial_entitlements WHERE persona_id = %s AND kind = 'photo'",
        persona,
    )
    world.sql(
        "INSERT INTO platform.entitlement_claims (run_key, entitlement_id, persona_id, kind) "
        "VALUES ('post-a', %s, %s, 'photo') RETURNING 1",
        line,
        persona,
    )
    world.sql(  # a run that ended unpublished gave its post back
        "INSERT INTO platform.entitlement_claims (run_key, entitlement_id, persona_id, "
        "kind, released_at) VALUES ('post-b', %s, %s, 'photo', now()) RETURNING 1",
        line,
        persona,
    )
    assert allowance(api, sam)["photos_left"] == 3


def test_a_claim_of_last_week_does_not_count(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    world.sql(
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, source, "
        "source_ref, valid_from, valid_until) VALUES (%s, %s, 'photo', 2, 'plan', 'alive', "
        "now() - interval '10 days', now() + interval '20 days') RETURNING 1",
        uuid4(),
        persona,
    )
    [(line,)] = world.sql("SELECT id FROM platform.genial_entitlements")
    for name, age in (("a", "9 days"), ("b", "2 days")):
        world.sql(
            "INSERT INTO platform.entitlement_claims (run_key, entitlement_id, persona_id, "
            f"kind, claimed_at) VALUES (%s, %s, %s, 'photo', now() - interval '{age}') "
            "RETURNING 1",
            name,
            line,
            persona,
        )
    # The line's week began 3 days ago: only the claim of 2 days ago is in it.
    assert allowance(api, sam)["photos_left"] == 1


def test_a_plan_that_ran_out_shows_none(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    world.sql(
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, source, "
        "source_ref, valid_from, valid_until) VALUES (%s, %s, 'photo', 4, 'plan', 'active', "
        "now() - interval '40 days', now() - interval '10 days') RETURNING 1",
        uuid4(),
        persona,
    )
    assert allowance(api, sam)["plan"] is None
    assert allowance(api, sam)["photos_left"] == 0


def test_the_ticket_is_a_weekly_photo_but_not_a_plan(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    world.sql(
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, source, "
        "source_ref, valid_from, valid_until) VALUES (%s, %s, 'photo', 1, 'ticket', 'x', "
        "now(), now() + interval '28 days') RETURNING 1",
        uuid4(),
        persona,
    )
    got = allowance(api, sam)
    assert got["plan"] is None and got["photos_left"] == 1
    # What My genials says: "1 photo a week until <date>".
    assert got["ticket"]["photos_per_week"] == 1
    until = datetime.fromisoformat(got["ticket"]["valid_until"])
    assert timedelta(days=27) < until - datetime.now(UTC) <= timedelta(days=28)


def test_the_ticket_photo_does_not_add_to_a_plan_that_runs(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    world.sql(
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, source, "
        "source_ref, valid_from, valid_until) VALUES (%s, %s, 'photo', 1, 'ticket', 'x', "
        "now(), now() + interval '28 days'), (%s, %s, 'photo', 4, 'plan', 'active', now(), "
        "now() + interval '7 days'), (%s, %s, 'video', 1, 'plan', 'active', now(), "
        "now() + interval '7 days') RETURNING 1",
        uuid4(), persona, uuid4(), persona, uuid4(), persona,
    )  # fmt: skip
    got = allowance(api, sam)
    assert (got["photos_left"], got["videos_left"]) == (
        4,
        1,
    )  # the plan's: no fifth photo
    assert (
        got["ticket"]["photos_per_week"] == 1
    )  # still shown: it is back when the plan ends


def test_no_ticket_when_none_runs(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    assert allowance(api, sam)["ticket"] is None
    world.sql(  # a ticket that ended
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, source, "
        "source_ref, valid_from, valid_until) VALUES (%s, %s, 'photo', 1, 'ticket', 'x', "
        "now() - interval '40 days', now() - interval '12 days') RETURNING 1",
        uuid4(),
        persona,
    )
    assert allowance(api, sam)["ticket"] is None


def test_only_the_owner_can_start_a_plan(api: ContractClient, world: World) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    persona = genial(world, sam)
    api.put("/me/genials/mochi_tea/plan", ana.token, json={"plan": "star"}, status=404)
    api.put("/me/genials/nobody/plan", sam.token, json={"plan": "star"}, status=404)
    assert lines(world, persona) == []


def test_a_genial_that_is_not_public_has_no_plan(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam, live=False)
    problem = api.put(
        "/me/genials/mochi_tea/plan", sam.token, json={"plan": "star"}, status=409
    )
    assert problem["code"] == "genial_not_live"
    assert lines(world, persona) == []

    world.sql(
        "UPDATE agent.personas SET published_at = now(), archived_at = now(), "
        "archived_by = 'owner', archived_reason = 'a test' WHERE id = %s RETURNING 1",
        persona,
    )
    api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "star"}, status=409)


def test_an_unknown_plan_is_refused(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    genial(world, sam)
    api.put("/me/genials/mochi_tea/plan", sam.token, json={"plan": "gold"}, status=422)


def test_the_plans_are_the_agents() -> None:
    """The agents read the lines this API writes: the plans can't drift apart."""
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[2] / "agents/src/genai_social/entitlements.py"
    )
    text = source.read_text()
    start = text.index("PLANS: dict")
    block = text[start : text.index("}\n", text.index('"superstar"', start)) + 2]
    found = {
        name: {
            kind: int(count)
            for kind, count in re.findall(r'"(photo|video)": (\d+)', row)
        }
        for name, row in re.findall(r'"(\w+)": \{([^}]*)\}', block)
    }
    assert found == PLANS


# --- Extra posts ---


def order(
    api: ContractClient, owner: Account, kind: str, handle: str = "mochi_tea", **kw: Any
) -> Any:
    return api.post(
        f"/me/genials/{handle}/extra-posts", owner.token, json={"kind": kind}, **kw
    )


def test_an_extra_photo_costs_sparks_and_writes_a_credit(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    buy(api, sam, "sparks-10")

    got = order(api, sam, "photo")
    assert got["balance"] == 10 - COSTS["photo"]
    assert got["allowance"]["extra_photos"] == 1
    assert lines(world, persona) == [
        ("photo", None, 1, "sparks", "photo for 5 Sparks", True)
    ]
    assert allowance(api, sam)["extra_photos"] == 1
    assert api.get("/me/sparks", sam.token) == {"balance": 5, "purchases_enabled": True}


def test_an_extra_video_costs_forty(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    genial(world, sam)
    buy(api, sam, "sparks-35")
    problem = order(api, sam, "video", status=409)
    assert problem["code"] == "not_enough_sparks"
    assert problem["detail"] == "This costs 40 Sparks and you have 35."
    buy(api, sam, "sparks-10")
    assert order(api, sam, "video")["balance"] == 5


def test_nothing_is_written_without_enough_sparks(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    order(api, sam, "photo", status=409)
    assert lines(world, persona) == []
    assert world.count("sparks_ledger") == 0


def test_a_posted_extra_is_not_left(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    buy(api, sam, "sparks-10")
    order(api, sam, "photo")
    order(api, sam, "photo")
    [(first, *_), _] = world.sql(
        "SELECT id FROM platform.genial_entitlements WHERE persona_id = %s ORDER BY id",
        persona,
    )
    world.sql(
        "INSERT INTO platform.entitlement_claims (run_key, entitlement_id, persona_id, kind) "
        "VALUES ('post-c', %s, %s, 'photo') RETURNING 1",
        first,
        persona,
    )
    assert allowance(api, sam)["extra_photos"] == 1
    assert order(api, sam, "photo", status=409)["code"] == "not_enough_sparks"


def test_a_retry_with_the_same_key_spends_once(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    buy(api, sam, "sparks-35")
    key = {"Idempotency-Key": str(uuid4())}
    first = order(api, sam, "photo", headers=key)
    again = order(api, sam, "photo", headers=key)
    assert first == again
    assert first["balance"] == 30
    assert len(lines(world, persona)) == 1


def test_only_a_public_genial_of_yours_takes_extras(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    genial(world, sam)
    genial(world, sam, "waiting_one", live=False)
    buy(api, sam, "sparks-35")
    buy(api, ana, "sparks-35")
    order(api, ana, "photo", status=404)
    assert (
        order(api, sam, "photo", "waiting_one", status=409)["code"] == "genial_not_live"
    )
    assert api.get("/me/sparks", sam.token) == {
        "balance": 35,
        "purchases_enabled": True,
    }


def test_two_taps_at_once_spend_what_there_is(
    api: ContractClient, world: World, http: TestClient
) -> None:
    sam = world.user("sam")
    genial(world, sam)
    buy(api, sam, "sparks-10")  # two photos: and three taps
    barrier = Barrier(3)

    def tap(_: int) -> int:
        barrier.wait()
        response = http.post(
            "/v0/me/genials/mochi_tea/extra-posts",
            headers={"Authorization": f"Bearer {sam.token}"},
            json={"kind": "photo"},
        )
        status: int = response.status_code
        return status

    with ThreadPoolExecutor(3) as pool:
        codes = sorted(pool.map(tap, range(3)))
    assert codes == [200, 200, 409]
    assert api.get("/me/sparks", sam.token) == {"balance": 0, "purchases_enabled": True}


# --- Nudges ---


def nudge(
    api: ContractClient, owner: Account, text: str = "Meets an old friend.", **kw: Any
) -> Any:
    return api.post(
        "/me/genials/mochi_tea/nudges", owner.token, json={"text": text}, **kw
    )


def paid(answer: Any) -> Any:
    """A nudge's answer without the nudge: the Sparks."""
    return {k: v for k, v in answer.items() if k != "nudge"}


def test_a_nudge_costs_five_and_is_kept(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    buy(api, sam, "sparks-10")

    assert paid(nudge(api, sam, "  Meets an old friend at the market. ")) == {
        "balance": 5,
        "purchases_enabled": True,
    }
    assert world.sql(
        "SELECT persona_id, user_id, text, used_at FROM platform.genial_nudges"
    ) == [(persona, sam.id, "Meets an old friend at the market.", None)]
    assert judge.calls == [("  Meets an old friend at the market. ", "spawn")]


def test_a_refused_nudge_costs_nothing(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.user("sam")
    genial(world, sam)
    buy(api, sam, "sparks-10")
    judge.table["Taylor"] = Verdict("block", ("real_person",))

    problem = nudge(api, sam, "Dates Taylor.", status=422)
    assert problem["code"] == "spawn_blocked"
    assert api.get("/me/sparks", sam.token) == {
        "balance": 10,
        "purchases_enabled": True,
    }
    assert world.count("genial_nudges") == 0


def test_a_nudge_nobody_judged_is_not_kept(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.user("sam")
    genial(world, sam)
    buy(api, sam, "sparks-10")
    judge.down = True
    assert nudge(api, sam, status=503)["code"] == "moderation_unavailable"
    assert api.get("/me/sparks", sam.token) == {
        "balance": 10,
        "purchases_enabled": True,
    }


def test_no_judging_without_sparks(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.user("sam")
    genial(world, sam)
    assert nudge(api, sam, status=409)["code"] == "not_enough_sparks"
    assert judge.calls == []


def test_a_nudge_retry_neither_judges_nor_spends_again(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.user("sam")
    genial(world, sam)
    buy(api, sam, "sparks-10")
    key = {"Idempotency-Key": str(uuid4())}
    assert paid(nudge(api, sam, headers=key)) == {
        "balance": 5,
        "purchases_enabled": True,
    }
    assert paid(nudge(api, sam, headers=key)) == {
        "balance": 5,
        "purchases_enabled": True,
    }
    assert len(judge.calls) == 1 and world.count("genial_nudges") == 1


def test_a_nudge_is_between_one_and_two_hundred_characters(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    genial(world, sam)
    buy(api, sam, "sparks-10")
    nudge(api, sam, "", status=422)
    nudge(api, sam, "x" * 201, status=422)
    assert paid(nudge(api, sam, "x" * 200)) == {"balance": 5, "purchases_enabled": True}


def test_a_nudge_for_a_genial_that_is_not_yours_is_a_404(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    genial(world, sam)
    buy(api, ana, "sparks-10")
    nudge(api, ana, status=404)
    assert judge.calls == []


# --- Purchases off (the alpha): the team grants plans and Sparks ---


@pytest.fixture
def closed(settings: Settings, judge: FakeClassifier) -> Iterator[TestClient]:
    off = settings.model_copy(update={"simulated_purchases": False})
    with TestClient(create_app(off, classifier=judge)) as client:
        yield client


def test_no_one_buys_a_plan_or_sparks_when_purchases_are_off(
    closed: TestClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    api = ContractClient(closed)

    problem = buy(api, sam, "sparks-10", status=403)
    assert problem["code"] == "purchases_disabled"
    assert problem["detail"] == "Plans are granted by the team during the alpha."
    assert (
        api.put(
            "/me/genials/mochi_tea/plan", sam.token, json={"plan": "star"}, status=403
        )["code"]
        == "purchases_disabled"
    )
    assert world.count("sparks_ledger") == 0 and lines(world, persona) == []
    assert api.get("/me/sparks", sam.token) == {
        "balance": 0,
        "purchases_enabled": False,
    }


def test_purchases_off_says_so_before_anything_else(
    closed: TestClient, world: World
) -> None:
    """Not your genial, or one that isn't public: still the same answer, nothing leaks."""
    sam, ana = world.user("sam"), world.user("ana")
    genial(world, sam, live=False)
    api = ContractClient(closed)
    for who in (sam, ana):
        api.put(
            "/me/genials/mochi_tea/plan", who.token, json={"plan": "star"}, status=403
        )
        api.put("/me/genials/nobody/plan", who.token, json={"plan": "star"}, status=403)


def test_sparks_the_team_granted_can_still_be_spent(
    closed: TestClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    world.sql(  # what the admin tool writes (services/agents, ledger reason 'grant')
        "INSERT INTO platform.sparks_ledger (id, user_id, delta, reason, ref) "
        "VALUES (%s, %s, 50, 'grant', 'a tester (by antoine)') RETURNING 1",
        uuid4(),
        sam.id,
    )
    api = ContractClient(closed)
    assert api.get("/me/sparks", sam.token) == {
        "balance": 50,
        "purchases_enabled": False,
    }
    got = order(api, sam, "photo")
    assert got["balance"] == 45 and got["allowance"]["extra_photos"] == 1
    assert paid(nudge(api, sam)) == {"balance": 40, "purchases_enabled": False}
    assert lines(world, persona) == [
        ("photo", None, 1, "sparks", "photo for 5 Sparks", True)
    ]


def test_a_plan_the_team_granted_shows_in_the_allowance(
    closed: TestClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    world.sql(
        "INSERT INTO platform.genial_entitlements (id, persona_id, kind, per_week, source, "
        "source_ref, valid_from, valid_until) VALUES (%s, %s, 'photo', 4, 'plan', 'active', "
        "now(), now() + interval '30 days'), (%s, %s, 'video', 1, 'plan', 'active', now(), "
        "now() + interval '30 days') RETURNING 1",
        uuid4(),
        persona,
        uuid4(),
        persona,
    )
    api = ContractClient(closed)
    [mine] = api.get("/me/genials", sam.token)["items"]
    assert mine["allowance"]["plan"]["name"] == "active"
    assert (mine["allowance"]["photos_left"], mine["allowance"]["videos_left"]) == (
        4,
        1,
    )


def followed(api: ContractClient, owner: Account) -> Any:
    return api.get("/me/genials/mochi_tea/nudges", owner.token)["items"]


def test_a_nudge_has_an_id_and_is_followed_to_its_post(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    buy(api, sam, "sparks-10")
    key = {"Idempotency-Key": str(uuid4())}

    sent = nudge(api, sam, "Meets an old friend.", headers=key)["nudge"]
    assert (sent["state"], sent["post_id"], sent["text"]) == (
        "sent",
        None,
        "Meets an old friend.",
    )
    assert nudge(api, sam, headers=key)["nudge"] == sent  # a retry finds it
    assert followed(api, sam) == [sent]

    for stage in ("taken", "filming"):  # what the agents write while a run holds it
        world.sql(
            "UPDATE platform.genial_nudges SET stage = %s, run_key = 'run' RETURNING 1",
            stage,
        )
        assert followed(api, sam)[0]["state"] == stage

    post = world.post(Agent(persona, "mochi_tea"))
    world.sql(
        "UPDATE platform.genial_nudges SET used_at = now(), post_id = %s, stage = NULL "
        "RETURNING 1",
        post,
    )
    [posted] = followed(api, sam)
    assert (posted["state"], posted["post_id"]) == ("posted", str(post))

    world.sql(
        "UPDATE platform.posts SET status = 'rejected', published_at = NULL RETURNING 1"
    )
    [gone] = followed(api, sam)
    assert (gone["state"], gone["post_id"]) == ("posted", None)


def test_an_archived_genials_waiting_nudge_is_dropped(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    persona = genial(world, sam)
    buy(api, sam, "sparks-10")
    first = nudge(api, sam, "One.")["nudge"]["id"]
    second = nudge(api, sam, "Two.")["nudge"]["id"]
    world.sql(
        "UPDATE platform.genial_nudges SET used_at = now() WHERE id = %s RETURNING 1",
        first,
    )
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'owner', "
        "archived_reason = 'a test' WHERE id = %s RETURNING 1",
        persona,
    )
    assert [(n["id"], n["state"]) for n in followed(api, sam)] == [
        (second, "dropped"),
        (first, "posted"),
    ]


def test_only_the_owner_reads_a_genials_nudges(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    genial(world, sam)
    path = "/me/genials/mochi_tea/nudges"
    assert followed(api, sam) == []
    assert api.get(path, ana.token, status=404)["code"] == "not_found"
    assert api.get(path, world.device(), status=403)["code"] == "sign_in_required"
