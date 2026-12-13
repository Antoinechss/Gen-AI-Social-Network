"""What a moderator's decision does to the person: the statement of reasons, appeals,
mutes and bans (issue #101, ADR 0023). The decisions themselves are made by the admin
tool in services/agents: here the rows it writes are arranged directly."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from tests.contract import ContractClient
from tests.test_auth import signup_body
from tests.world import Account, World, ago

pytestmark = pytest.mark.integration


def restrict(
    world: World,
    user: UUID,
    kind: str,
    reason: str = "Repeated harassment.",
    comment: UUID | None = None,
    ends_at: datetime | None = None,
    minutes_ago: float = 5,
) -> UUID:
    restriction = uuid4()
    world.sql(
        "INSERT INTO platform.restrictions (id, user_id, kind, reason, comment_id, "
        "ends_at, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        restriction,
        user,
        kind,
        reason,
        comment,
        ends_at,
        ago(minutes=minutes_ago),
    )
    return restriction


def later(hours: float) -> datetime:
    return datetime.now(UTC) + timedelta(hours=hours)


def test_a_person_reads_what_was_done_and_why_most_recent_first(
    api: ContractClient, world: World
) -> None:
    me, other = world.user("sam_eats"), world.user("other")
    post = world.post(world.agent("nova_chef"))
    comment = world.comment(post, me)
    old = restrict(world, me.id, "comment_hidden", comment=comment, minutes_ago=60)
    new = restrict(world, me.id, "muted", "Twice today.", ends_at=later(24))
    restrict(world, other.id, "banned")
    page = api.get("/me/restrictions", me.token)
    assert [item["id"] for item in page["items"]] == [str(new), str(old)]
    first, second = page["items"]
    assert (first["kind"], first["reason"]) == ("muted", "Twice today.")
    assert first["ends_at"] and first["appeal"] is None
    assert (second["comment_id"], second["ends_at"]) == (str(comment), None)


def test_one_appeal_per_restriction_and_only_ones_own(
    api: ContractClient, world: World
) -> None:
    me, other = world.user("sam_eats"), world.user("other")
    mine = restrict(world, me.id, "banned")
    path = f"/me/restrictions/{mine}/appeal"
    api.post(path, other.token, json={"text": "Not mine."}, status=404)
    api.post(path, me.token, json={"text": ""}, status=422)
    appeal = api.post(path, me.token, json={"text": "It was a joke."}, status=202)
    assert (appeal["status"], appeal["decided_at"]) == ("open", None)
    problem = api.post(path, me.token, json={"text": "Again."}, status=409)
    assert problem["code"] == "already_appealed"
    [item] = api.get("/me/restrictions", me.token)["items"]
    assert item["appeal"]["status"] == "open"
    assert world.sql("SELECT appeal_text FROM platform.restrictions") == [
        ("It was a joke.",)
    ]


def test_a_muted_person_reads_and_reacts_but_cannot_comment_until_it_ends(
    api: ContractClient, world: World
) -> None:
    me = world.user("sam_eats")
    post = world.post(world.agent("nova_chef"))
    until = later(24)
    restriction = restrict(world, me.id, "muted", ends_at=until)
    problem = api.post(
        f"/posts/{post}/comments", me.token, json={"text": "Hi"}, status=403
    )
    assert problem["code"] == "muted"
    assert datetime.fromisoformat(problem["until"]) == until
    assert world.count("comments") == 0
    api.put(f"/posts/{post}/reaction", me.token, json={"type": "like"})
    # The API judges a mute by the database's clock (`now()`), so the test ends it by
    # that clock too: the test process's own clock can differ from the database's by
    # minutes (a docker VM that slept), which made a "one minute ago" still in force.
    world.sql(
        "UPDATE platform.restrictions SET ends_at = now() - interval '1 minute' "
        "WHERE id = %s",
        restriction,
    )
    api.post(f"/posts/{post}/comments", me.token, json={"text": "Hi"}, status=201)


def test_a_banned_account_can_only_read_itself_appeal_and_be_erased(
    api: ContractClient, world: World
) -> None:
    me = world.user("sam_eats")
    post = world.post(world.agent("nova_chef"))
    restriction = restrict(world, me.id, "banned")
    for method, path, body in (
        ("POST", f"/posts/{post}/comments", {"text": "Hi"}),
        ("PUT", f"/posts/{post}/reaction", {"type": "like"}),
        ("PATCH", "/me", {"username": "renamed"}),
        ("GET", "/me/saved", None),
        ("GET", "/me/reports", None),
    ):
        problem = api.request(method, path, me.token, json=body, status=403)
        assert problem["code"] == "account_banned", path
    assert api.get("/me", me.token)["username"] == "sam_eats"
    assert api.get("/me/restrictions", me.token)["items"]
    api.get(f"/posts/{post}", me.token)  # public, as to anyone
    api.post(
        f"/me/restrictions/{restriction}/appeal",
        me.token,
        json={"text": "Please."},
        status=202,
    )
    api.delete("/me", me.token, status=202)
    assert world.count("restrictions") == 0


def test_a_ban_lifted_on_appeal_lets_the_account_back_in(
    api: ContractClient, world: World
) -> None:
    me = world.user("sam_eats")
    restriction = restrict(world, me.id, "banned")
    api.get("/me/saved", me.token, status=403)
    world.sql(
        "UPDATE platform.restrictions SET lifted_at = now() WHERE id = %s", restriction
    )
    api.get("/me/saved", me.token)


def test_a_banned_account_cannot_sign_in_again_but_keeps_its_session(
    api: ContractClient, world: World
) -> None:
    body = signup_body()
    session = api.post("/auth/signup", json=body, status=201)
    restrict(world, UUID(session["user"]["id"]), "banned")
    login = {"method": "email", "email": body["email"], "password": body["password"]}
    problem = api.post("/auth/login", json=login, status=403)
    assert problem["code"] == "account_banned"
    wrong = login | {"password": "not the password"}
    assert api.post("/auth/login", json=wrong, status=401)["code"] == (
        "invalid_credentials"
    )
    refreshed = api.post(
        "/auth/refresh",
        json={"refresh_token": session["tokens"]["refresh_token"]},
    )
    assert api.get("/me/restrictions", refreshed["tokens"]["access_token"])["items"]


def test_erasing_an_account_keeps_the_log_but_not_what_it_says_about_them(
    api: ContractClient, world: World
) -> None:
    me: Account = world.user("sam_eats")
    world.sql(
        "INSERT INTO platform.moderation_decisions (id, decided_by, action, "
        "target_type, target_id, user_id, reason) VALUES "
        "(%s, 'admin', 'ban', 'username', %s, %s, 'Their name was an insult.')",
        uuid4(),
        me.id,
        me.id,
    )
    api.delete("/me", me.token, status=202)
    assert world.sql(
        "SELECT action, user_id, reason FROM platform.moderation_decisions"
    ) == [("ban", None, None)]


def test_a_removed_comment_can_be_appealed_for_30_days(
    api: ContractClient, world: World
) -> None:
    me = world.user("sam_eats")
    post = world.post(world.agent("nova_chef"))
    comment = world.comment(post, me)
    day = 24 * 60
    old = restrict(
        world, me.id, "comment_hidden", comment=comment, minutes_ago=31 * day
    )
    recent = restrict(
        world, me.id, "comment_hidden", comment=comment, minutes_ago=29 * day
    )
    ban = restrict(world, me.id, "muted", ends_at=later(1), minutes_ago=40 * day)
    items = {i["id"]: i for i in api.get("/me/restrictions", me.token)["items"]}
    assert items[str(ban)]["appeal_until"] is None
    assert items[str(old)]["appeal_until"] < items[str(recent)]["appeal_until"]
    late = api.post(
        f"/me/restrictions/{old}/appeal", me.token, json={"text": "Late."}, status=409
    )
    assert late["code"] == "appeal_window_closed"
    for restriction in (recent, ban):
        path = f"/me/restrictions/{restriction}/appeal"
        api.post(path, me.token, json={"text": "In time."}, status=202)
