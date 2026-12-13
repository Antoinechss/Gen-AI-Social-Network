"""Moderation of human comments and usernames (ADR 0023), with a fake judge."""

import asyncio
import json
import threading
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from platform_api.app import create_app
from platform_api.moderation import classifier as classifier_module
from platform_api.moderation.classifier import (
    ClassifierDown,
    RemoteClassifier,
    parse_verdict,
)
from platform_api.moderation.fake import FakeClassifier
from platform_api.moderation.rules import PRIVATE_DATA, private_data
from platform_api.moderation.service import Moderator, rescore_pending, text_hash
from platform_api.moderation.verdict import CATEGORIES, REASONS, TIERS, Tier, Verdict
from platform_api.security import AccessTokens
from platform_api.settings import InvalidConfiguration, Settings
from tests.conftest import TEST_SECRET
from tests.contract import ContractClient
from tests.test_auth import signup_body
from tests.world import World

THREAT = Verdict("block", ("threat",))
THREAT_REASON = REASONS["threat"]
SPICY = Verdict("queue", ("hate",))

# --- Code rules ---


@pytest.mark.parametrize(
    "text",
    [
        "call me on +33 6 12 34 56 78",
        "it's 555-123-4567",
        "mail me at someone@example.com",
        "she lives at 12 Baker Street",
        "12 rue de la Paix",
        "0612345678",
    ],
)
def test_private_data_is_blocked_by_code(text: str) -> None:
    verdict = private_data(text)
    assert verdict is not None and verdict.tier == "block"
    assert verdict.categories == (PRIVATE_DATA,)
    assert verdict.reason == REASONS["private_data"]


@pytest.mark.parametrize(
    "text",
    [
        "Greenland is 2.2 million km2",
        "I give it 10 out of 10",
        "lol you're wrong",
        "1,000,000,000 views",
        "1.000.000.000 views",
        "2024 2025 2026",
        "a 10 minute drive",
        "5 min drive",
        "2 cars on the road",
        "3 guys in the street",
        "stuck 3 hours in the fast lane",
    ],
)
def test_ordinary_numbers_and_banter_are_not_private_data(text: str) -> None:
    assert private_data(text) is None


@pytest.mark.parametrize("tier", [t for t in TIERS if t != "publish"])
@pytest.mark.parametrize("categories", [(), *((c,) for c in sorted(CATEGORIES))])
def test_what_a_person_is_told_for_a_block_or_a_queue_is_never_empty(
    tier: Tier, categories: tuple[str, ...]
) -> None:
    """A statement of reasons (DSA): fixed text, whatever the judge said."""
    assert Verdict(tier, categories).reason.strip()


def test_private_data_is_blocked_without_asking_the_judge() -> None:
    fake = FakeClassifier()
    judged = asyncio.run(Moderator(fake).judge("my email is a@b.co", "comment"))
    assert judged.verdict.tier == "block" and fake.calls == []  # free, and instant


def test_a_judge_that_is_down_publishes_and_marks_the_text_unjudged() -> None:
    fake = FakeClassifier()
    fake.down = True
    judged = asyncio.run(Moderator(fake).judge("hello", "comment"))
    assert judged.verdict.tier == "publish" and judged.scored is False
    assert asyncio.run(Moderator(fake).judge("a@b.co", "comment")).scored is True


def test_the_same_comment_has_the_same_hash_whatever_the_spacing_and_case() -> None:
    key = b"secret"
    assert text_hash("You  are\nBAD ", key) == text_hash("you are bad", key)
    assert text_hash("you are bad", key) != text_hash("you are good", key)


def test_the_hash_is_keyed_so_a_short_blocked_text_cannot_be_recovered_from_it() -> (
    None
):
    import hashlib

    plain = hashlib.sha256(b"555-123-4567").hexdigest()
    assert text_hash("555-123-4567", b"server secret") != plain
    assert text_hash("555-123-4567", b"one") != text_hash("555-123-4567", b"two")


# --- The remote judge (services/agents' moderation server) ---


class Server:
    """A moderation server that answers what a test says, and keeps what it was sent."""

    def __init__(self) -> None:
        self.status = 200
        self.body: bytes = b'{"tier": "publish", "categories": [], "reason": ""}'
        self.delay = 0.0
        self.seen: list[tuple[str, dict[str, Any]]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                outer.seen.append(
                    (
                        self.headers.get("Authorization", ""),
                        json.loads(self.rfile.read(length)),
                    )
                )
                if outer.delay:
                    import time

                    time.sleep(outer.delay)
                if outer.status in (301, 302):
                    self.send_response(outer.status)
                    self.send_header("Location", "http://127.0.0.1:1/elsewhere")
                    self.end_headers()
                    return
                self.send_response(outer.status)
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *args: object) -> None:
                return

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.http.server_port}"

    def stop(self) -> None:
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server() -> Iterator[Server]:
    found = Server()
    yield found
    found.stop()


def remote(server: Server, timeout: float = 2.0) -> RemoteClassifier:
    return RemoteClassifier(server.url, SecretStr("tok-" + "x" * 30), timeout)


def test_the_remote_judge_sends_only_the_text_and_the_kind_with_the_token(
    server: Server,
) -> None:
    server.body = b'{"tier": "block", "categories": ["threat"], "reason": "free text"}'
    verdict = asyncio.run(remote(server).judge("I will find you", "comment"))
    # What the person is told is ours, per category: never the model's own words.
    assert verdict == Verdict("block", ("threat",)) and verdict.reason == THREAT_REASON
    ((auth, body),) = server.seen
    assert auth == "Bearer tok-" + "x" * 30
    assert body == {"text": "I will find you", "kind": "comment"}


@pytest.mark.parametrize(
    "answer",
    [
        b"not json",
        b'{"tier": "ban", "categories": [], "reason": ""}',
        b'{"tier": "queue", "categories": ["spam"], "reason": ""}',
        b'{"tier": "queue", "extra": 1}',
        b'["queue"]',
        b'{"tier": "queue", "reason": "' + b"x" * 300 + b'"}',
    ],
)
def test_an_unusable_answer_is_a_judge_that_is_down(
    server: Server, answer: bytes
) -> None:
    server.body = answer
    with pytest.raises(ClassifierDown):
        asyncio.run(remote(server).judge("hi", "comment"))
    with pytest.raises(ValueError):
        parse_verdict(answer)


@pytest.mark.parametrize("status", [401, 413, 422, 500, 503])
def test_an_error_status_is_a_judge_that_is_down(server: Server, status: int) -> None:
    server.status = status
    with pytest.raises(ClassifierDown):
        asyncio.run(remote(server).judge("hi", "comment"))


def test_a_redirect_is_not_followed_so_the_token_only_goes_to_our_server(
    server: Server,
) -> None:
    server.status = 302
    with pytest.raises(ClassifierDown):
        asyncio.run(remote(server).judge("hi", "comment"))
    handler = classifier_module._NoRedirects()
    request = urllib.request.Request(server.url)
    refused = handler.redirect_request(  # type: ignore[func-returns-value]
        request, None, 302, "Found", {}, "http://evil.example/"
    )
    assert refused is None


def test_a_slow_judge_is_given_up_on_at_the_timeout(server: Server) -> None:
    import time

    server.delay = 1.5
    started = time.monotonic()
    with pytest.raises(ClassifierDown) as caught:
        asyncio.run(remote(server, timeout=0.2).judge("hi", "comment"))
    assert time.monotonic() - started < 1.0
    assert "tok-" not in repr(caught.value) and caught.value.__cause__ is None


def test_a_spawn_form_is_given_longer_than_a_comment(server: Server) -> None:
    server.delay = 0.6
    classifier = RemoteClassifier(
        server.url, SecretStr("tok-" + "x" * 30), 0.2, {"spawn": 3.0}
    )
    with pytest.raises(ClassifierDown):
        asyncio.run(classifier.judge("hi", "comment"))
    assert asyncio.run(classifier.judge("a form", "spawn")).tier == "publish"


def test_the_spawn_wait_is_ten_seconds_by_default() -> None:
    assert Settings(jwt_secret=SecretStr("x" * 40)).moderation_spawn_timeout_s == 10.0


def test_a_server_that_is_not_there_is_a_judge_that_is_down() -> None:
    dead = RemoteClassifier("http://127.0.0.1:1", SecretStr("x" * 32), 0.5)
    with pytest.raises(ClassifierDown):
        asyncio.run(dead.judge("hi", "comment"))


def test_the_url_must_be_http() -> None:
    with pytest.raises(ValueError, match="http"):
        RemoteClassifier("file:///etc/passwd", SecretStr("x" * 32))


def test_the_remote_backend_needs_its_url_and_token() -> None:
    with pytest.raises(InvalidConfiguration, match="API_MODERATION_URL"):
        Settings(jwt_secret=SecretStr("x" * 40), moderation_backend="remote").check()
    Settings(
        jwt_secret=SecretStr("x" * 40),
        moderation_backend="remote",
        moderation_url="http://moderation:8001",
        moderation_token=SecretStr("t" * 32),
    ).check()


# --- Through the API ---

pytestmark = pytest.mark.integration


@dataclass
class Moderated:
    api: ContractClient
    world: World
    classifier: FakeClassifier
    settings: Settings


@pytest.fixture
def moderated(settings: Settings) -> Iterator[Moderated]:
    fake = FakeClassifier({"THREAT": THREAT, "SPICY": SPICY, "xthreatx": THREAT})
    with TestClient(create_app(settings, classifier=fake)) as http:
        yield Moderated(
            ContractClient(http),
            World(settings.database_url, AccessTokens(TEST_SECRET)),
            fake,
            settings,
        )


def comment(
    m: Moderated, token: str, post: object, text: str, status: int = 201
) -> Any:
    return m.api.post(
        f"/posts/{post}/comments",
        token,
        json={"text": text, "parent_id": None},
        status=status,
    )


def test_banter_publishes_and_leaves_nothing_behind(moderated: Moderated) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    comment(m, m.world.user("sam_eats").token, post, "your pasta is a crime, chef")
    assert m.world.count("comments") == 1
    assert (
        m.world.count("moderation_items") == 0
        and m.world.count("moderation_blocks") == 0
    )


def test_the_judge_is_asked_only_for_the_text_and_never_for_an_agents_budget(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    comment(m, m.world.user("sam_eats").token, post, "nice")
    assert m.classifier.calls == [("nice", "comment")]


def test_a_queue_comment_publishes_at_once_and_is_queued_without_its_text(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    made = comment(m, m.world.user("sam_eats").token, post, "SPICY take")
    assert m.world.count("comments") == 1
    ((target, target_id, tier, categories),) = m.world.sql(
        "SELECT target_type, target_id, tier, categories FROM platform.moderation_items"
    )
    assert (target, str(target_id), tier, categories) == (
        "comment",
        made["id"],
        "queue",
        ["hate"],
    )
    assert "SPICY" not in str(m.world.sql("SELECT * FROM platform.moderation_items"))


def test_a_blocked_comment_is_refused_with_a_reason_and_not_published(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    problem = comment(
        m, m.world.user("sam_eats").token, post, "THREAT: I will find you", status=422
    )
    assert problem["code"] == "validation_failed"
    assert problem["errors"] == [{"pointer": "/text", "message": THREAT_REASON}]
    assert m.world.count("comments") == 0
    assert m.world.count("moderation_blocks") == 1  # kept although the request failed
    assert "find you" not in str(
        m.world.sql("SELECT * FROM platform.moderation_blocks")
    )


def test_a_blocked_comment_posted_again_is_blocked_without_a_new_call_and_counts_once(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    comment(m, sam.token, post, "THREAT: I will find you", status=422)
    calls = len(m.classifier.calls)
    again = comment(m, sam.token, post, "threat:   i will FIND you", status=422)
    assert again["errors"][0]["message"] == THREAT_REASON
    assert (
        len(m.classifier.calls) == calls
    )  # the judge is not asked, and not paid, again
    assert m.world.count("moderation_blocks") == 1
    comment(m, m.world.user("ana").token, post, "THREAT: I will find you", status=422)
    assert (
        m.world.count("moderation_blocks") == 2
    )  # another user is judged on their own


def test_after_the_window_the_same_comment_is_judged_again(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    comment(m, sam.token, post, "THREAT: I will find you", status=422)
    m.world.sql(
        "UPDATE platform.moderation_blocks SET created_at = now() - interval '11 minutes'"
    )
    calls = len(m.classifier.calls)
    comment(m, sam.token, post, "THREAT: I will find you", status=422)
    assert (
        len(m.classifier.calls) == calls + 1 and m.world.count("moderation_blocks") == 2
    )


def test_private_data_is_blocked_by_code_even_with_the_judge_down(
    moderated: Moderated,
) -> None:
    m = moderated
    m.classifier.down = True
    post = m.world.post(m.world.agent("nova_chef"))
    problem = comment(
        m,
        m.world.user("sam_eats").token,
        post,
        "her number is 555-123-4567",
        status=422,
    )
    assert problem["errors"][0]["message"] == REASONS["private_data"]


def test_if_the_judge_is_down_comments_publish_and_are_judged_later(
    moderated: Moderated,
) -> None:
    m = moderated
    m.classifier.down = True
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    comment(m, sam.token, post, "THREAT: I will find you")  # fail open: published
    comment(m, sam.token, post, "a lovely post")
    assert m.world.count("comments") == 2
    assert m.world.count("moderation_items", "tier = 'pending'") == 2

    async def rescore() -> int:
        engine = create_async_engine(m.settings.database_url)
        try:
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            return await rescore_pending(sessions, Moderator(m.classifier))
        finally:
            await engine.dispose()

    assert asyncio.run(rescore()) == 0  # still down: nothing is lost or changed
    assert m.world.count("moderation_items", "tier = 'pending'") == 2
    m.classifier.down = False
    assert asyncio.run(rescore()) == 2
    ((tier, would_block, categories),) = m.world.sql(
        "SELECT tier, would_block, categories FROM platform.moderation_items"
    )
    assert (tier, would_block, categories) == ("queue", True, ["threat"])
    assert m.world.count("comments") == 2  # hiding is the admin's decision


def test_a_username_the_judge_blocks_is_refused(moderated: Moderated) -> None:
    m = moderated
    problem = m.api.post(
        "/auth/signup", json=signup_body(username="xthreatx"), status=422
    )
    assert problem["errors"][0]["pointer"] == "/username"
    assert m.world.count("users") == 0
    assert m.classifier.calls[-1][1] == "username"


def test_a_queue_username_is_allowed_but_queued(moderated: Moderated) -> None:
    m = moderated
    m.classifier.table["spicy_name"] = SPICY
    session = m.api.post(
        "/auth/signup", json=signup_body(username="spicy_name"), status=201
    )
    assert session["user"]["username"] == "spicy_name"
    assert (
        m.world.count("moderation_items", "target_type = 'username' AND tier = 'queue'")
        == 1
    )
    user = m.world.user("plain_name")  # changing it is judged too
    m.api.patch("/me", user.token, json={"username": "xthreatx"}, status=422)
    assert m.world.count("users", "username = 'plain_name'") == 1


def test_a_later_username_change_requeues_with_the_new_verdict(
    moderated: Moderated,
) -> None:
    m = moderated
    m.classifier.table["spicy_one"] = Verdict("queue", ("hate",))
    m.classifier.table["spicy_two"] = Verdict("queue", ("harassment",))
    user = m.world.user("plain_name")
    m.api.patch("/me", user.token, json={"username": "spicy_one"})
    m.api.patch("/me", user.token, json={"username": "spicy_two"})
    ((categories,),) = m.world.sql("SELECT categories FROM platform.moderation_items")
    assert categories == ["harassment"]


def test_a_slow_judge_holds_no_lock_on_the_account(moderated: Moderated) -> None:
    """The text is judged before the account row is locked, so erasing the account or
    changing the username never waits behind the judge."""
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    gate = threading.Event()
    m.classifier.gate = gate
    results: list[object] = []
    thread = threading.Thread(
        target=lambda: results.append(
            comment(m, sam.token, post, "a perfectly fine comment")
        )
    )
    thread.start()
    try:
        assert m.classifier.entered.wait(10)
        # FOR UPDATE NOWAIT fails at once if the request holds any lock on the row.
        assert (
            len(
                m.world.sql(
                    "SELECT id FROM platform.users WHERE id = %s FOR UPDATE NOWAIT",
                    sam.id,
                )
            )
            == 1
        )
        idle = m.world.sql(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND state = 'idle in transaction'"
        )
        assert idle[0][0] == 0
    finally:
        gate.set()
        thread.join(10)
    assert len(results) == 1 and m.world.count("comments") == 1


def test_a_slow_judge_holds_no_lock_on_a_username_change(moderated: Moderated) -> None:
    m = moderated
    user = m.world.user("plain_name")
    gate = threading.Event()
    m.classifier.gate = gate
    thread = threading.Thread(
        target=lambda: m.api.patch("/me", user.token, json={"username": "new_name"})
    )
    thread.start()
    try:
        assert m.classifier.entered.wait(10)
        assert m.world.sql(
            "SELECT id FROM platform.users WHERE id = %s FOR UPDATE NOWAIT", user.id
        )
    finally:
        gate.set()
        thread.join(10)
    assert m.world.count("users", "username = 'new_name'") == 1


def test_a_comment_on_a_missing_post_is_not_sent_to_the_judge(
    moderated: Moderated,
) -> None:
    m = moderated
    problem = comment(
        m, m.world.user("sam_eats").token, uuid4(), "THREAT: hello", status=404
    )
    assert problem["code"] == "not_found"
    assert m.classifier.calls == [] and m.world.count("moderation_blocks") == 0


def test_old_block_hashes_are_removed_when_a_new_one_is_written(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    comment(m, sam.token, post, "THREAT: one", status=422)
    m.world.sql(
        "UPDATE platform.moderation_blocks SET created_at = now() - interval '31 days'"
    )
    comment(m, sam.token, post, "THREAT: two", status=422)
    assert m.world.count("moderation_blocks") == 1


def test_with_moderation_off_everything_publishes_unjudged(
    settings: Settings, world: World
) -> None:
    with TestClient(create_app(settings)) as http:
        api = ContractClient(http)
        post = world.post(world.agent("nova_chef"))
        api.post(
            f"/posts/{post}/comments",
            world.user("sam_eats").token,
            json={"text": "THREAT I will find you at 555-123-4567", "parent_id": None},
            status=201,
        )
    assert world.count("moderation_items") == 0


def test_a_signup_with_a_device_token_holds_no_connection_during_the_call(
    moderated: Moderated,
) -> None:
    """The device token is checked in the database: the username is judged before."""
    m = moderated
    device = m.world.device()
    gate = threading.Event()
    m.classifier.gate = gate
    results: list[Any] = []
    thread = threading.Thread(
        target=lambda: results.append(
            m.api.post(
                "/auth/signup",
                device,
                json=signup_body(username="fresh_name"),
                status=201,
            )
        )
    )
    thread.start()
    try:
        assert m.classifier.entered.wait(10)
        idle = m.world.sql(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND state = 'idle in transaction'"
        )
        assert idle[0][0] == 0
    finally:
        gate.set()
        thread.join(10)
    assert len(results) == 1 and m.world.count("users", "username = 'fresh_name'") == 1


def test_a_username_change_to_the_same_name_is_not_judged_again(
    moderated: Moderated,
) -> None:
    m = moderated
    user = m.world.user("plain_name")
    m.api.patch("/me", user.token, json={"username": "plain_name"})
    assert m.classifier.calls == []
    m.api.patch("/me", user.token, json={"username": "other_name"})
    assert m.classifier.calls == [("other_name", "username")]


def test_changing_the_username_is_rate_limited_because_each_try_is_a_paid_call(
    settings: Settings, world: World
) -> None:
    fake = FakeClassifier()
    limited = settings.model_copy(update={"rate_limits": True})
    with TestClient(create_app(limited, classifier=fake)) as http:
        api = ContractClient(http)
        user = world.user("plain_name")
        for number in range(5):
            api.patch("/me", user.token, json={"username": f"name_{number}"})
        api.patch("/me", user.token, json={"username": "name_6"}, status=429)
    assert len(fake.calls) == 5  # the sixth was never judged
