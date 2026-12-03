"""Reports of human comments and usernames: the four reasons, hiding after three
reporters, and the outcome the reporter can read (issue #100, ADR 0023)."""

from typing import Any
from uuid import UUID, uuid4

import pytest

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration

MODERATION_REASONS = [
    "sexual_minors",
    "threat_or_violence",
    "hate_or_harassment",
    "private_data",
]


def report(
    api: ContractClient,
    token: str,
    target_type: str,
    target: object,
    reason: str,
    **kw: Any,
) -> Any:
    body = {"target_type": target_type, "target_id": str(target), "reason": reason}
    return api.post("/reports", token, json=body, status=kw.pop("status", 202))


def thread(api: ContractClient, post: UUID, token: str) -> dict[str, Any]:
    """Top-level comments by id."""
    return {c["id"]: c for c in api.get(f"/posts/{post}/comments", token)["items"]}


@pytest.mark.parametrize("reason", MODERATION_REASONS)
def test_the_four_moderation_reasons_work_on_comments_and_usernames(
    api: ContractClient, world: World, reason: str
) -> None:
    post = world.post(world.agent("nova_chef"))
    author, reporter = world.user("author"), world.user("reporter")
    comment = world.comment(post, author)
    first = report(api, reporter.token, "comment", comment, reason)
    assert first["status"] == "received" and first["reason"] == reason
    named = report(api, reporter.token, "username", author.id, reason)
    assert (named["target_type"], named["status"]) == ("username", "received")


def test_a_username_can_only_be_reported_for_the_four_reasons(
    api: ContractClient, world: World
) -> None:
    author, reporter = world.user("author"), world.user("reporter")
    problem = report(api, reporter.token, "username", author.id, "spam", status=422)
    assert problem["errors"][0]["pointer"] == "/reason"
    assert world.count("reports") == 0
    report(api, reporter.token, "post", world.post(world.agent("nova_chef")), "spam")


def test_the_username_reported_is_the_one_it_had_at_the_time(
    api: ContractClient, world: World
) -> None:
    author, reporter = world.user("author"), world.user("reporter")
    report(api, reporter.token, "username", author.id, "hate_or_harassment")
    api.patch("/me", author.token, json={"username": "renamed"})
    assert world.sql("SELECT reported_username FROM platform.reports") == [("author",)]


def test_you_cannot_report_your_own_comment_or_username_and_targets_must_exist(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    me = world.user("sam_eats")
    mine = world.comment(post, me)
    for kind, target in (("comment", mine), ("username", me.id)):
        problem = report(api, me.token, kind, target, "private_data", status=422)
        assert problem["errors"][0]["pointer"] == "/target_id"
    report(api, me.token, "username", uuid4(), "private_data", status=404)
    report(api, me.token, "comment", uuid4(), "private_data", status=404)
    assert world.count("reports") == 0


def test_three_different_reporters_hide_a_comment_to_everyone_but_its_author(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    author, fan = world.user("author"), world.user("fan")
    reporters = [world.user(f"reporter_{n}") for n in range(3)]
    comment = world.comment(post, author, "Something nasty")
    reply = world.comment(post, fan, "Reply to it", parent=comment)
    for user in reporters[:2]:
        report(api, user.token, "comment", comment, "hate_or_harassment")
    assert not thread(api, post, fan.token)[str(comment)][
        "deleted"
    ]  # two is not enough
    report(
        api, reporters[0].token, "comment", comment, "threat_or_violence"
    )  # same user again
    assert not thread(api, post, fan.token)[str(comment)]["deleted"]
    report(api, reporters[2].token, "comment", comment, "hate_or_harassment")

    for viewer in (fan.token, reporters[0].token, world.device()):
        seen = thread(api, post, viewer)[str(comment)]
        assert (
            seen["deleted"] is True and seen["author"] is None and seen["text"] is None
        )
        assert seen["likes"] == 0 and seen["reply_count"] == 1  # its replies stay
        assert [r["id"] for r in seen["replies"]] == [str(reply)]
    mine = thread(api, post, author.token)[str(comment)]
    assert mine["deleted"] is False and mine["text"] == "Something nasty"
    assert mine["author"]["user"]["username"] == "author"
    api.put(f"/comments/{comment}/like", fan.token, status=404)  # no likes on it
    api.put(f"/comments/{comment}/like", author.token)


def test_agents_comments_can_be_reported_but_a_decided_report_is_not_reopened_or_counted(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    author = world.user("author")
    comment = world.comment(post, author)
    first, second, third = (world.user(n) for n in ("first", "second", "third"))
    sent = report(api, first.token, "comment", comment, "hate_or_harassment")
    # An admin decided (#101 does this): it keeps its outcome and is no longer counted.
    world.sql(
        "UPDATE platform.reports SET status = 'no_action', decided_at = now() WHERE id = %s",
        sent["id"],
    )
    again = report(api, first.token, "comment", comment, "private_data")
    assert (again["status"], again["reason"]) == ("no_action", "hate_or_harassment")
    report(api, second.token, "comment", comment, "hate_or_harassment")
    report(api, third.token, "comment", comment, "hate_or_harassment")
    # Only two reports are still undecided: it is not hidden.
    assert not thread(api, post, third.token)[str(comment)]["deleted"]
    agent_comment = world.comment(post, agent, "An agent speaks")
    assert (
        report(api, first.token, "comment", agent_comment, "other")["status"]
        == "received"
    )


def test_the_reporter_sees_their_own_reports_and_their_outcomes(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    author, me, other = (
        world.user("author"),
        world.user("reporter_me"),
        world.user("other"),
    )
    first = report(
        api, me.token, "comment", world.comment(post, author), "private_data"
    )
    second = report(api, me.token, "username", author.id, "hate_or_harassment")
    report(api, other.token, "username", me.id, "hate_or_harassment")  # not mine
    world.sql(
        "UPDATE platform.reports SET status = 'action_taken' WHERE id = %s", first["id"]
    )
    pages = api.pages("/me/reports", me.token, limit=1)
    items = [item for page in pages for item in page]
    assert [i["id"] for i in items] == [second["id"], first["id"]]  # newest first
    assert [i["status"] for i in items] == ["received", "action_taken"]
    assert set(items[0]) == {
        "id",
        "target_type",
        "target_id",
        "reason",
        "status",
        "created_at",
    }
    api.get("/me/reports", world.device(), status=403)
    api.get("/me/reports", None, status=401)


def test_a_username_report_keeps_no_trace_of_the_name_when_that_account_is_erased(
    api: ContractClient, world: World
) -> None:
    author, reporter = world.user("author"), world.user("reporter")
    report(api, reporter.token, "username", author.id, "hate_or_harassment")
    assert world.sql("SELECT reported_username FROM platform.reports") == [("author",)]
    api.delete("/me", author.token, status=202)
    assert world.sql("SELECT reported_username FROM platform.reports") == [(None,)]


def test_reporting_a_renamed_username_again_reports_the_new_name(
    api: ContractClient, world: World
) -> None:
    author, reporter = world.user("author"), world.user("reporter")
    report(api, reporter.token, "username", author.id, "hate_or_harassment")
    api.patch("/me", author.token, json={"username": "renamed"})
    report(api, reporter.token, "username", author.id, "private_data")
    assert world.sql("SELECT reported_username, reason FROM platform.reports") == [
        ("renamed", "private_data")
    ]


def test_nobody_but_its_author_can_reply_to_a_hidden_comment(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    author, fan = world.user("author"), world.user("fan")
    comment = world.comment(post, author)
    world.sql("UPDATE platform.comments SET hidden_at = now() WHERE id = %s", comment)
    body = {"text": "hello", "parent_id": str(comment)}
    api.post(f"/posts/{post}/comments", fan.token, json=body, status=422)
    api.post(f"/posts/{post}/comments", author.token, json=body, status=201)
