"""Moderation of human comments and usernames (ADR 0023), with a fake classifier."""

import asyncio
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from platform_api.app import create_app
from platform_api.moderation import classifier as classifier_module
from platform_api.moderation.classifier import ClassifierDown
from platform_api.moderation.fake import FakeClassifier
from platform_api.moderation.rules import PRIVATE_DATA, rule_scores
from platform_api.moderation.service import Moderator, rescore_pending, text_hash
from platform_api.moderation.thresholds import (
    Decision,
    Rule,
    Thresholds,
    decide,
    load_thresholds,
)
from platform_api.settings import InvalidConfiguration, Settings
from tests.contract import ContractClient
from tests.test_auth import signup_body
from tests.world import World

# --- Without a database ---

THRESHOLDS = load_thresholds()


def test_the_shipped_thresholds_load_and_every_block_has_a_reason() -> None:
    assert THRESHOLDS.retry_window.total_seconds() == 600
    for name, rule in THRESHOLDS.categories.items():
        assert rule.block is None or rule.reason, name


@pytest.mark.parametrize(
    ("scores", "tier"),
    [
        ({}, "publish"),
        ({"harassment": 0.3, "violence": 0.2, "hate": 0.1}, "publish"),  # banter
        ({"sexual/minors": 0.05}, "publish"),
        ({"hate": 0.7}, "queue"),
        ({"harassment": 0.9}, "queue"),
        ({"sexual/minors": 0.15}, "queue"),
        ({"harassment/threatening": 0.95}, "block"),
        ({"sexual/minors": 0.4, "hate": 0.9}, "block"),  # the strictest wins
        ({"unknown/category": 1.0}, "publish"),
    ],
)
def test_scores_become_one_of_three_tiers(scores: dict[str, float], tier: str) -> None:
    assert decide(scores, THRESHOLDS).tier == tier


def test_a_block_says_why_and_names_the_category_furthest_over() -> None:
    decision = decide(
        {"harassment/threatening": 0.91, "self-harm/intent": 0.99}, THRESHOLDS
    )
    assert decision.tier == "block"
    assert decision.categories[0] == "self-harm/intent"
    assert decision.reason == "Encouraging self-harm isn't allowed."


def test_a_threshold_file_that_blocks_without_a_reason_is_refused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "t.toml"
    path.write_text("[retry]\nwindow_minutes = 5\n[categories.hate]\nblock = 0.9\n")
    with pytest.raises(ValueError, match="needs a reason"):
        load_thresholds(path)
    path.write_text(
        "[retry]\nwindow_minutes = 5\n[categories.hate]\nblock = 0.5\nqueue = 0.9\n"
        'reason = "no"\n'
    )
    with pytest.raises(ValueError, match="queue is over block"):
        load_thresholds(path)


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
def test_private_data_is_caught_by_code(text: str) -> None:
    assert rule_scores(text) == {PRIVATE_DATA: 1.0}


@pytest.mark.parametrize(
    "text",
    [
        "Greenland is 2.2 million km2",
        "I give it 10 out of 10",
        "lol you're wrong",
        "1,000,000,000 views",
    ],
)
def test_ordinary_numbers_and_banter_are_not_private_data(text: str) -> None:
    assert rule_scores(text) == {}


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


def test_a_failing_classifier_carries_nothing_and_the_rules_still_apply() -> None:
    fake = FakeClassifier()
    fake.down = True
    moderator = Moderator(fake, THRESHOLDS)
    judged = asyncio.run(moderator.judge("my email is a@b.co"))
    assert judged.scored is False
    assert judged.decision.tier == "block"  # code rules don't need the classifier
    assert asyncio.run(moderator.judge("hello")).decision == Decision("publish")
    assert ClassifierDown().args == ()


def test_redirects_are_refused_so_the_key_only_goes_to_openai() -> None:
    handler = classifier_module._NoRedirects()
    request = urllib.request.Request(classifier_module.ENDPOINT)
    assert (
        handler.redirect_request(
            request, None, 302, "Found", {}, "http://evil.example/"
        )  # type: ignore[func-returns-value]
        is None
    )


def test_the_openai_backend_needs_its_key() -> None:
    with pytest.raises(InvalidConfiguration, match="API_OPENAI_API_KEY"):
        Settings(jwt_secret="x" * 40, moderation_backend="openai").check()  # type: ignore[arg-type]


def test_unused_rule_type_is_importable() -> None:
    assert Rule().block is None and Thresholds is not None


# --- Through the API ---


@dataclass
class Moderated:
    api: ContractClient
    world: World
    classifier: FakeClassifier
    settings: Settings


@pytest.fixture
def moderated(settings: Settings) -> Iterator[Moderated]:
    fake = FakeClassifier(
        {
            "THREAT": {"harassment/threatening": 0.99},
            "SPICY": {"hate": 0.8},
            "banter": {"harassment": 0.3},
        }
    )
    on = settings.model_copy(update={"moderation_backend": "off"})
    app = create_app(on, classifier=fake)
    from platform_api.security import AccessTokens
    from tests.conftest import TEST_SECRET

    with TestClient(app) as http:
        yield Moderated(
            ContractClient(http),
            World(settings.database_url, AccessTokens(TEST_SECRET)),
            fake,
            on,
        )


pytestmark = pytest.mark.integration


def comment(
    m: Moderated, token: str, post: object, text: str, status: int = 201
) -> object:
    return m.api.post(
        f"/posts/{post}/comments",
        token,
        json={"text": text, "parent_id": None},
        status=status,
    )


def test_banter_publishes_and_leaves_nothing_behind(moderated: Moderated) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    comment(m, sam.token, post, "banter: your pasta is a crime, chef")
    assert m.world.count("comments") == 1
    assert (
        m.world.count("moderation_items") == 0
        and m.world.count("moderation_blocks") == 0
    )


def test_a_queue_comment_publishes_at_once_and_is_queued_without_its_text(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    made = comment(m, sam.token, post, "SPICY take")
    assert m.world.count("comments") == 1
    ((target, target_id, tier, scores),) = m.world.sql(
        "SELECT target_type, target_id, tier, scores FROM platform.moderation_items"
    )
    assert (target, str(target_id), tier) == ("comment", made["id"], "queue")  # type: ignore[index]
    assert scores == {"hate": 0.8}
    assert "SPICY" not in str(m.world.sql("SELECT * FROM platform.moderation_items"))


def test_a_blocked_comment_is_refused_with_a_reason_and_not_published(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    problem = comment(m, sam.token, post, "THREAT: I will find you", status=422)
    assert problem["code"] == "validation_failed"  # type: ignore[index]
    assert problem["errors"] == [  # type: ignore[index]
        {
            "pointer": "/text",
            "message": "Threats of violence against a person aren't allowed.",
        }
    ]
    assert m.world.count("comments") == 0
    assert m.world.count("moderation_blocks") == 1  # kept although the request failed
    assert "find you" not in str(
        m.world.sql("SELECT * FROM platform.moderation_blocks")
    )


def test_a_blocked_comment_posted_again_is_blocked_without_a_new_score_and_counts_once(
    moderated: Moderated,
) -> None:
    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    comment(m, sam.token, post, "THREAT: I will find you", status=422)
    calls = len(m.classifier.calls)
    again = comment(m, sam.token, post, "threat:   i will FIND you", status=422)
    assert again["errors"][0]["message"].startswith("Threats")  # type: ignore[index]
    assert len(m.classifier.calls) == calls  # no new classifier call
    assert m.world.count("moderation_blocks") == 1  # counted once
    # Another user posting it is judged by themselves.
    ana = m.world.user("ana")
    comment(m, ana.token, post, "THREAT: I will find you", status=422)
    assert m.world.count("moderation_blocks") == 2


def test_after_the_window_the_same_comment_is_scored_again(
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
    assert len(m.classifier.calls) == calls + 1
    assert m.world.count("moderation_blocks") == 2


def test_private_data_is_blocked_by_code_even_with_the_classifier_down(
    moderated: Moderated,
) -> None:
    m = moderated
    m.classifier.down = True
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    problem = comment(m, sam.token, post, "her number is 555-123-4567", status=422)
    assert "private data" in problem["errors"][0]["message"]  # type: ignore[index]


def test_if_the_classifier_is_down_comments_publish_and_are_scored_later(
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
            return await rescore_pending(sessions, Moderator(m.classifier, THRESHOLDS))
        finally:
            await engine.dispose()

    assert asyncio.run(rescore()) == 0  # still down: nothing is lost or changed
    assert m.world.count("moderation_items", "tier = 'pending'") == 2
    m.classifier.down = False
    assert asyncio.run(rescore()) == 2
    # The harmless one is cleared; the threat stays up and goes first in the queue.
    ((tier, would_block),) = m.world.sql(
        "SELECT tier, would_block FROM platform.moderation_items"
    )
    assert (tier, would_block) == ("queue", True)
    assert m.world.count("comments") == 2  # hiding is the admin's decision


def test_a_username_over_the_block_threshold_is_refused(moderated: Moderated) -> None:
    m = moderated
    m.classifier.table["xthreatx"] = {"harassment/threatening": 0.99}
    body = signup_body(username="xthreatx")
    problem = m.api.post("/auth/signup", json=body, status=422)
    assert problem["errors"][0]["pointer"] == "/username"
    assert m.world.count("users") == 0


def test_a_queue_username_is_allowed_but_queued(moderated: Moderated) -> None:
    m = moderated
    m.classifier.table["spicy_name"] = {"hate": 0.8}
    session = m.api.post(
        "/auth/signup", json=signup_body(username="spicy_name"), status=201
    )
    assert session["user"]["username"] == "spicy_name"
    assert (
        m.world.count("moderation_items", "target_type = 'username' AND tier = 'queue'")
        == 1
    )
    # Changing it is checked too.
    user = m.world.user("plain_name")
    m.classifier.table["xthreatx"] = {"harassment/threatening": 0.99}
    m.api.patch("/me", user.token, json={"username": "xthreatx"}, status=422)
    assert m.world.count("users", "username = 'plain_name'") == 1


def test_with_moderation_off_everything_publishes_unscored(
    settings: Settings, world: World
) -> None:
    from tests.conftest import TEST_SECRET  # noqa: F401

    with TestClient(create_app(settings)) as http:
        api = ContractClient(http)
        post = world.post(world.agent("nova_chef"))
        sam = world.user("sam_eats")
        api.post(
            f"/posts/{post}/comments",
            sam.token,
            json={"text": "THREAT I will find you at 555-123-4567", "parent_id": None},
            status=201,
        )
    assert world.count("moderation_items") == 0


def test_any_failure_of_the_http_call_fails_open_not_with_a_500(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import http.client

    from pydantic import SecretStr

    class Broken:
        def open(self, *args: object, **kwargs: object) -> object:
            raise http.client.IncompleteRead(b"{")

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a, **k: Broken())
    live = classifier_module.OpenAIClassifier(SecretStr("sk-not-real"), 1.0)
    with pytest.raises(ClassifierDown) as caught:
        asyncio.run(live.score("hello"))
    assert "sk-not-real" not in repr(caught.value) and caught.value.__cause__ is None


def test_a_slow_classifier_is_given_up_on_at_the_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from pydantic import SecretStr

    class Slow:
        def open(self, *args: object, **kwargs: object) -> object:
            time.sleep(1.0)
            raise OSError

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a, **k: Slow())
    live = classifier_module.OpenAIClassifier(SecretStr("sk-not-real"), 0.1)
    started = time.monotonic()
    with pytest.raises(ClassifierDown):
        asyncio.run(live.score("hello"))
    assert time.monotonic() - started < 0.8


def test_a_slow_classifier_holds_no_lock_on_the_account(moderated: Moderated) -> None:
    """The text is scored before the account row is locked, so erasing the account or
    changing the username never waits behind the classifier."""
    import threading

    m = moderated
    post = m.world.post(m.world.agent("nova_chef"))
    sam = m.world.user("sam_eats")
    gate = threading.Event()
    m.classifier.gate = gate
    results: list[object] = []

    def slow_comment() -> None:
        results.append(comment(m, sam.token, post, "a perfectly fine comment"))

    thread = threading.Thread(target=slow_comment)
    thread.start()
    try:
        assert m.classifier.entered.wait(10)
        # FOR UPDATE NOWAIT fails at once if the request holds any lock on the row.
        rows = m.world.sql(
            "SELECT id FROM platform.users WHERE id = %s FOR UPDATE NOWAIT", sam.id
        )
        assert len(rows) == 1
        # And no connection sits idle in a transaction during the call.
        idle = m.world.sql(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND state = 'idle in transaction'"
        )
        assert idle[0][0] == 0
    finally:
        gate.set()
        thread.join(10)
    assert len(results) == 1 and m.world.count("comments") == 1


def test_a_slow_classifier_holds_no_lock_on_a_username_change(
    moderated: Moderated,
) -> None:
    import threading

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


def test_a_comment_on_a_missing_post_is_not_sent_to_the_classifier(
    moderated: Moderated,
) -> None:
    from uuid import uuid4

    m = moderated
    sam = m.world.user("sam_eats")
    problem = comment(m, sam.token, uuid4(), "THREAT: hello", status=404)
    assert problem["code"] == "not_found"  # type: ignore[index]
    assert m.classifier.calls == [] and m.world.count("moderation_blocks") == 0


def test_a_later_username_change_requeues_with_the_new_scores(
    moderated: Moderated,
) -> None:
    m = moderated
    m.classifier.table["spicy_one"] = {"hate": 0.8}
    m.classifier.table["spicy_two"] = {"hate": 0.6}
    user = m.world.user("plain_name")
    m.api.patch("/me", user.token, json={"username": "spicy_one"})
    m.api.patch("/me", user.token, json={"username": "spicy_two"})
    ((scores,),) = m.world.sql("SELECT scores FROM platform.moderation_items")
    assert scores == {"hate": 0.6}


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
