"""Our own analytics: app opens and closes, and post views (issue #102)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from tests.contract import ContractClient
from tests.test_auth import signup_body
from tests.world import World

pytestmark = pytest.mark.integration


def event(kind: str = "app_open", **overrides: Any) -> dict[str, Any]:
    body = {
        "event_id": str(uuid4()),
        "kind": kind,
        "session_id": str(uuid4()),
        "occurred_at": datetime.now(UTC).isoformat(),
    }
    return body | overrides


def view(post: object, **overrides: Any) -> dict[str, Any]:
    body = {
        "post_id": str(post),
        "view_id": str(uuid4()),
        "watch_time_ms": 1500,
        "completion": 0.95,
    }
    return body | overrides


def test_app_events_are_kept_once_for_devices_and_users(
    api: ContractClient, world: World
) -> None:
    device, user = world.device(), world.user("sam_eats")
    opened = event()
    batch = {"events": [opened, event("app_close", session_id=opened["session_id"])]}
    for _ in range(2):  # a resent batch counts once
        api.post("/app-events", device, json=batch, status=202)
    api.post("/app-events", user.token, json={"events": [event()]}, status=202)
    assert world.count("events") == 3
    assert world.count("events", "user_id = %s AND device_id IS NULL", user.id) == 1
    assert world.count("events", "session_id = %s", opened["session_id"]) == 2


def test_a_devices_clock_is_kept_within_a_day(
    api: ContractClient, world: World
) -> None:
    events = [event(occurred_at=f"{year}-01-01T00:00:00Z") for year in (1990, 2090)]
    api.post("/app-events", world.device(), json={"events": events}, status=202)
    now = datetime.now(UTC)
    for (at,) in world.sql("SELECT occurred_at FROM platform.events"):
        assert isinstance(at, datetime)
        assert abs(at - now) <= timedelta(days=1, minutes=1)


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "post_view"},
        {"occurred_at": "2026-12-03T10:00:00"},  # no time zone
        {"session_id": "x"},
        {"ip": "203.0.113.7"},
    ],
)
def test_an_invalid_event_rejects_the_batch(
    api: ContractClient, world: World, bad: dict[str, str]
) -> None:
    batch = {"events": [event(), event(**bad)]}
    api.post("/app-events", world.device(), json=batch, status=422)
    assert world.count("events") == 0


def test_each_new_view_is_also_an_event(api: ContractClient, world: World) -> None:
    post = world.post(world.agent("nova_chef"))
    user = world.user("sam_eats")
    batch = {"events": [view(post), view(post, completion=0.2), view(uuid4())]}
    for _ in range(2):
        api.post("/views", user.token, json=batch, status=202)
    assert world.sql(
        "SELECT kind, user_id, post_id, watch_time_ms, completed FROM platform.events "
        "ORDER BY completed"
    ) == [
        ("post_view", user.id, post, 1500, False),
        ("post_view", user.id, post, 1500, True),
    ]


def test_signing_up_takes_the_devices_events_and_erasing_removes_them(
    api: ContractClient, world: World
) -> None:
    anonymous = api.post("/auth/anonymous", status=201)["tokens"]["access_token"]
    api.post("/app-events", anonymous, json={"events": [event()]}, status=202)
    session = api.post("/auth/signup", anonymous, json=signup_body(), status=201)
    assert world.count("events", "user_id = %s", session["user"]["id"]) == 1
    api.delete("/me", session["tokens"]["access_token"], status=202)
    assert world.count("events") == 0


def test_signing_in_later_does_not_take_a_devices_events(
    api: ContractClient, world: World
) -> None:
    body = signup_body()
    api.post("/auth/signup", json=body, status=201)
    anonymous = api.post("/auth/anonymous", status=201)["tokens"]["access_token"]
    api.post("/app-events", anonymous, json={"events": [event()]}, status=202)
    login = {"method": "email", "email": body["email"], "password": body["password"]}
    api.post("/auth/login", anonymous, json=login)
    assert world.count("events", "user_id IS NULL") == 1


def test_nothing_about_the_request_is_stored(world: World) -> None:
    columns = {
        name
        for (name,) in world.sql(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'platform' AND table_name = 'events'"
        )
    }
    assert columns == {
        "event_id",
        "kind",
        "user_id",
        "device_id",
        "session_id",
        "post_id",
        "watch_time_ms",
        "completed",
        "occurred_at",
        "received_at",
    }


def test_erasing_removes_the_events_of_views_a_sign_in_gave_the_account(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    body = signup_body()
    api.post("/auth/signup", json=body, status=201)
    anonymous = api.post("/auth/anonymous", status=201)["tokens"]["access_token"]
    api.post("/views", anonymous, json={"events": [view(post)]}, status=202)
    api.post("/app-events", anonymous, json={"events": [event()]}, status=202)
    login = {"method": "email", "email": body["email"], "password": body["password"]}
    session = api.post("/auth/login", anonymous, json=login)
    api.delete("/me", session["tokens"]["access_token"], status=202)
    # The view was the account's, so its copy goes; the app's open never was.
    assert world.sql("SELECT kind FROM platform.events") == [("app_open",)]
