"""Spawning a genial: suggestions judged before anyone sees them, and votes."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.moderation.fake import FakeClassifier
from platform_api.moderation.verdict import Verdict
from platform_api.security import AccessTokens
from platform_api.settings import Settings
from tests.conftest import TEST_SECRET
from tests.contract import ContractClient
from tests.world import Account, World, ago

pytestmark = pytest.mark.integration

SOL = {
    "name": "Sol",
    "concept": "A lighthouse keeper who bakes bread for passing sailors.",
    "niche": "slow coastal life",
    "city": "Porto",
}


@dataclass
class Judged:
    api: ContractClient
    world: World
    classifier: FakeClassifier


@pytest.fixture
def judged(settings: Settings) -> Iterator[Judged]:
    fake = FakeClassifier(
        {
            "REALPERSON": Verdict("block", ("real_person",)),
            "UNSURE": Verdict("queue", ("brand",)),
        }
    )
    with TestClient(create_app(settings, classifier=fake)) as http:
        world = World(settings.database_url, AccessTokens(TEST_SECRET))
        yield Judged(ContractClient(http), world, fake)


def member(world: World, username: str, days: float = 3) -> Account:
    account = world.user(username)
    world.sql(
        "UPDATE platform.users SET created_at = %s WHERE id = %s RETURNING 1",
        ago(days=days),
        account.id,
    )
    return account


def suggest(
    j: Judged, who: Account, status: int = 201, **fields: object
) -> dict[str, Any]:
    made: dict[str, Any] = j.api.post(
        "/spawn/suggestions", who.token, json=SOL | fields, status=status
    )
    return made


def listed(j: Judged, token: str, **params: object) -> list[str]:
    page = j.api.get("/spawn/suggestions", token, params=params)
    return [item["name"] for item in page["items"]]


def test_a_clean_suggestion_is_listed_at_once(judged: Judged) -> None:
    sam = member(judged.world, "sam")

    made = suggest(judged, sam)

    assert (made["status"], made["votes"], made["show_credit"]) == ("listed", 0, True)
    assert made["author"]["username"] == "sam"
    assert listed(judged, judged.world.device()) == ["Sol"]
    [(text, kind)] = judged.classifier.calls
    assert kind == "suggestion"
    assert text == (
        f"Name: Sol\nNiche: slow coastal life\nCity: Porto\nConcept: {SOL['concept']}"
    )


def test_an_unsure_one_waits_and_only_its_author_sees_it(judged: Judged) -> None:
    sam = member(judged.world, "sam")

    assert suggest(judged, sam, name="UNSURE")["status"] == "in_review"

    assert listed(judged, judged.world.device()) == []
    mine = judged.api.get("/me/suggestions", sam.token)["items"]
    assert [m["status"] for m in mine] == ["in_review"]
    assert judged.world.sql("SELECT categories FROM platform.suggestions") == [
        (["brand"],)
    ]


@pytest.mark.parametrize("how", ["down", "off"])
def test_nothing_unjudged_is_listed(
    judged: Judged, api: ContractClient, how: str
) -> None:
    sam = member(judged.world, "sam")
    judged.classifier.down = True
    client = judged.api if how == "down" else api  # `api` runs without a judge

    made = client.post("/spawn/suggestions", sam.token, json=SOL, status=201)

    assert made["status"] == "in_review"
    assert listed(judged, sam.token) == []


def test_a_blocked_one_is_refused_and_not_kept(judged: Judged) -> None:
    sam = member(judged.world, "sam")

    problem = suggest(judged, sam, status=422, name="REALPERSON")

    assert problem["code"] == "suggestion_blocked"
    assert problem["detail"] == "A genial can't be, or be based on, a real person."
    assert judged.world.count("suggestions") == 0


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        (
            {"concept": "See www.example.com for the whole idea of it."},
            "validation_failed",
        ),
        (
            {"concept": "Write to me at someone@example.org about this."},
            "suggestion_blocked",
        ),
    ],
)
def test_links_and_private_data_never_reach_the_judge(
    judged: Judged, fields: dict[str, str], code: str
) -> None:
    sam = member(judged.world, "sam")

    assert suggest(judged, sam, status=422, **fields)["code"] == code

    assert judged.classifier.calls == []
    assert judged.world.count("suggestion_attempts") == 0


def test_three_a_day_blocked_ones_included(judged: Judged) -> None:
    sam = member(judged.world, "sam")
    suggest(judged, sam)
    suggest(judged, sam, status=422, name="REALPERSON")
    suggest(judged, sam)

    assert suggest(judged, sam, status=429)["code"] == "rate_limited"

    assert len(judged.classifier.calls) == 3
    judged.world.sql(
        "UPDATE platform.suggestion_attempts SET created_at = %s RETURNING 1",
        ago(days=2),
    )
    suggest(judged, sam)


def test_visitors_and_muted_people_cannot_suggest(judged: Judged) -> None:
    judged.api.post("/spawn/suggestions", judged.world.device(), json=SOL, status=403)
    sam = member(judged.world, "sam")
    judged.world.sql(
        "INSERT INTO platform.restrictions (id, user_id, kind, reason, ends_at) "
        "VALUES (gen_random_uuid(), %s, 'muted', 'x', now() + interval '1 day') "
        "RETURNING 1",
        sam.id,
    )

    assert suggest(judged, sam, status=403)["code"] == "muted"
    assert judged.classifier.calls == []


def vote(j: Judged, who: Account, suggestion: str, status: int = 200) -> dict[str, Any]:
    state: dict[str, Any] = j.api.put(
        f"/spawn/suggestions/{suggestion}/vote", who.token, status=status
    )
    return state


def test_votes_count_once_and_sort_the_list(judged: Judged) -> None:
    sam, ana = member(judged.world, "sam"), member(judged.world, "ana")
    first = suggest(judged, sam)["id"]
    suggest(judged, sam, name="Later")

    assert vote(judged, ana, first)["votes"] == 1
    assert vote(judged, ana, first)["votes"] == 1
    assert vote(judged, sam, first)["votes"] == 2

    assert listed(judged, ana.token) == ["Sol", "Later"]
    assert listed(judged, ana.token, sort="new") == ["Later", "Sol"]
    page = judged.api.get("/spawn/suggestions", ana.token, params={"limit": 1})
    assert page["items"][0]["viewer"] == {"voted": True}
    rest = judged.api.get(
        "/spawn/suggestions", ana.token, params={"cursor": page["next_cursor"]}
    )
    assert [item["name"] for item in rest["items"]] == ["Later"]

    gone = judged.api.delete(f"/spawn/suggestions/{first}/vote", ana.token)
    assert (gone["voted"], gone["votes"]) == (False, 1)


def test_new_accounts_and_unlisted_suggestions_take_no_vote(judged: Judged) -> None:
    sam, new = member(judged.world, "sam"), member(judged.world, "new", days=0)
    shown = suggest(judged, sam)["id"]
    waiting = suggest(judged, sam, name="UNSURE")["id"]

    assert vote(judged, new, shown, status=403)["code"] == "account_too_new"
    vote(judged, sam, waiting, status=404)


def test_only_the_author_changes_or_deletes(judged: Judged) -> None:
    sam, ana = member(judged.world, "sam"), member(judged.world, "ana")
    shown = suggest(judged, sam)["id"]
    path = f"/me/suggestions/{shown}"

    judged.api.patch(path, ana.token, json={"show_credit": False}, status=403)
    judged.api.delete(f"/spawn/suggestions/{shown}", ana.token, status=403)
    off = judged.api.patch(path, sam.token, json={"show_credit": False})
    assert off["show_credit"] is False
    judged.api.delete(f"/spawn/suggestions/{shown}", sam.token, status=204)
    assert judged.world.count("suggestions") == 0


def spawn(world: World, suggestion: str, persona: UUID) -> None:
    world.sql(
        "UPDATE platform.suggestions SET status = 'spawned', persona_id = %s "
        "WHERE id = %s RETURNING 1",
        persona,
        suggestion,
    )


def test_a_spawned_genial_says_who_if_they_want(judged: Judged) -> None:
    sam, ana = member(judged.world, "sam"), member(judged.world, "ana")
    sol = judged.world.agent("sol")
    made = suggest(judged, sam)["id"]
    spawn(judged.world, made, sol.id)

    def credit(who: Account) -> str | None:
        found = judged.api.get("/agents/sol", who.token)["spawned_by"]
        return str(found["username"]) if found else None

    assert credit(ana) == "sam"
    [item] = judged.api.get("/spawn/suggestions", ana.token)["items"]
    assert item["genial"]["handle"] == "sol"
    judged.api.patch(f"/me/suggestions/{made}", sam.token, json={"show_credit": False})
    assert credit(ana) is None
    judged.api.patch(f"/me/suggestions/{made}", sam.token, json={"show_credit": True})
    judged.api.post(f"/users/{sam.id}/block", ana.token, status=204)
    assert credit(ana) is None
    assert listed(judged, ana.token) == []


def test_origin_says_spawned_even_when_the_credit_is_off(judged: Judged) -> None:
    sam, ana = member(judged.world, "sam"), member(judged.world, "ana")
    sol, nova = judged.world.agent("sol"), judged.world.agent("nova_chef")
    made = suggest(judged, sam)["id"]
    spawn(judged.world, made, sol.id)
    post = judged.world.post(sol)

    def profile(handle: str = "sol") -> dict[str, object]:
        found: dict[str, object] = judged.api.get(f"/agents/{handle}", ana.token)
        return found

    def header() -> dict[str, object]:
        agent: dict[str, object] = judged.api.get(f"/posts/{post}", ana.token)["agent"]
        return agent

    for seen in (profile(), header()):
        assert seen["origin"] == "spawned"
        assert seen["spawned_by"] == {
            "id": str(sam.id),
            "username": "sam",
            "created_at": judged.api.get("/agents/sol", ana.token)["spawned_by"][
                "created_at"
            ],
        }
    judged.api.patch(f"/me/suggestions/{made}", sam.token, json={"show_credit": False})
    for seen in (profile(), header()):
        assert seen["origin"] == "spawned"
        assert seen["spawned_by"] is None
    assert profile("nova_chef")["origin"] == "house"
    assert nova.handle == "nova_chef"


def test_reports_and_erasure(judged: Judged) -> None:
    sam, ana = member(judged.world, "sam"), member(judged.world, "ana")
    sol = judged.world.agent("sol")
    made = suggest(judged, sam)["id"]
    report = {"target_type": "suggestion", "target_id": made, "reason": "impersonation"}

    judged.api.post("/reports", sam.token, json=report, status=422)
    receipt = judged.api.post("/reports", ana.token, json=report, status=202)
    assert receipt["target_type"] == "suggestion"
    vote(judged, ana, made)
    spawn(judged.world, made, sol.id)

    judged.api.delete("/me", sam.token, status=202)

    assert judged.world.count("suggestions") == 0
    assert judged.world.count("suggestion_votes") == 0
    assert judged.api.get("/agents/sol", ana.token)["spawned_by"] is None
