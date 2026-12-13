"""The Spawns page and the kill switch's command, over fakes; the real queries are in
tests/integration/test_spawn_queue.py."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.moderation import ReasonRequired
from genai_social.admin.spawns import (
    MAX_REASON,
    SpawnLine,
    SpawnsOverview,
    SwitchState,
)
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW

AUTH = {"Authorization": f"Bearer {TOKEN}"}
LINE = SpawnLine(
    uuid4(),
    "Mochi <b>",
    "creating",
    "drawing_looks",
    "looks",
    "0/3",
    "held",
    None,
    NOW,
    NOW,
)


class FakeSpawns:
    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled
        self.changes: list[tuple[bool, str, str]] = []

    async def overview(self) -> SpawnsOverview:
        return SpawnsOverview(
            switch=SwitchState(self.enabled, "the owner's go", "Antoine", NOW),
            by_status={"creating": 1, "spawned": 2},
            recent=[LINE],
        )

    async def set_switch(self, enabled: bool, reason: str, by: str) -> None:
        if not reason.strip():
            raise ReasonRequired("A reason is required.")
        self.changes.append((enabled, reason, by))


def client(store: FakeSpawns | None) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        spawns=store,
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False)


def test_the_page_shows_the_switch_the_counts_and_the_latest_spawns() -> None:
    page = client(FakeSpawns()).get("/spawns", headers=AUTH)
    assert page.status_code == 200
    text = page.text
    assert "Off" in text and "the owner&#39;s go" in text and "Antoine" in text
    assert "Turn it on" in text and "spawned" in text
    assert "Mochi &lt;b&gt;" in text and "<b>" not in text  # a name is never markup
    assert 'href="/spawns"' in text  # in the menu
    on = client(FakeSpawns(enabled=True)).get("/spawns", headers=AUTH)
    assert "Turn it off" in on.text and "Turn it on" not in on.text


def test_the_switch_needs_the_token_and_a_reason() -> None:
    store = FakeSpawns()
    http = client(store)
    assert http.get("/spawns").status_code == 303  # to the login
    assert http.post(
        "/spawns/switch", data={"action": "on", "reason": "x"}
    ).status_code in (303, 401, 403)
    assert store.changes == []
    refused = http.post(
        "/spawns/switch", headers=AUTH, data={"action": "on", "reason": " "}
    )
    assert refused.status_code == 422 and "A reason is required." in refused.text
    done = http.post(
        "/spawns/switch",
        headers=AUTH,
        data={"action": "on", "reason": "the owner's go"},
    )
    assert done.status_code == 303 and done.headers["location"] == "/spawns"
    [(enabled, reason, by)] = store.changes
    assert enabled is True and reason == "the owner's go" and by
    assert (
        http.post(
            "/spawns/switch", headers=AUTH, data={"action": "maybe", "reason": "x"}
        ).status_code
        == 422
    )


def test_without_a_store_there_is_no_page_and_no_menu_entry() -> None:
    http = client(None)
    assert http.get("/spawns", headers=AUTH).status_code == 404
    assert (
        http.post(
            "/spawns/switch", headers=AUTH, data={"action": "on", "reason": "x"}
        ).status_code
        == 404
    )
    assert 'href="/spawns"' not in http.get("/queue", headers=AUTH).text


def test_the_reason_has_a_limit_the_page_says() -> None:
    assert (
        f'maxlength="{MAX_REASON}"'
        in client(FakeSpawns()).get("/spawns", headers=AUTH).text
    )


# --- The command ---


class FakeQueue:
    def __init__(self) -> None:
        self.enabled = False
        self.calls: list[tuple[bool, str, str]] = []

    async def set_switch(self, enabled: bool, *, reason: str, by: str) -> None:
        self.enabled = enabled
        self.calls.append((enabled, reason, by))

    async def switched(self) -> tuple[bool, datetime | None]:
        return self.enabled, datetime(2026, 12, 13, tzinfo=UTC)


def command(queue: FakeQueue, *argv: str) -> tuple[int, list[str]]:
    from genai_social.spawn.switch import run

    lines: list[str] = []
    return asyncio.run(run(queue, argv, lines.append)), lines  # type: ignore[arg-type]


def test_the_command_reads_and_switches_with_a_reason_and_a_name() -> None:
    queue = FakeQueue()
    assert command(queue, "status") == (
        0,
        ["spawns: off (since 2026-12-13 00:00:00+00:00)"],
    )
    assert command(queue, "on")[0] == 2 and queue.calls == []  # no reason, no name
    assert command(queue, "on", "--reason", "go", "--by", "me")[0] == 0
    assert queue.enabled and queue.calls == [(True, "go", "me")]
    assert command(queue, "off", "--reason", "stop", "--by", "me")[1][0].startswith(
        "spawns: off"
    )
