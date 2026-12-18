"""Engagement: pure selection/check logic, then EngagementWorkflow on Temporal."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from temporalio.client import Client

from genai_social.agents.reasoning.engagement import (
    REPLIES_PER_DAY,
    check_drafts,
    reply_budget,
    select_candidates,
)
from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.schemas.loop import Comment, EngagementConfig
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.models import EngagementResult
from tests.fakes import FakeDeps, FakeMemory
from tests.helpers import (
    OTHER_CHARACTER,
    human_comment,
    in_temporal,
    reply_record,
    setup,
)


def drafts_for(comments: list[Comment], prefix: str = "Thanks") -> ReplyBatch:
    return ReplyBatch(
        replies=tuple(
            ReplyDraft(
                comment_id=c.comment_id, text=f"{prefix} #{i}, glad you liked it"
            )
            for i, c in enumerate(comments)
        )
    )


def engage(
    fakes: FakeDeps, runs: int = 1, config: EngagementConfig | None = None
) -> list[EngagementResult]:
    async def scenario(client: Client, task_queue: str) -> list[EngagementResult]:
        return [
            await client.execute_workflow(
                EngagementWorkflow.run,
                args=[OTHER_CHARACTER.core.id, config or EngagementConfig()],
                id=f"engage-{uuid4()}",
                task_queue=task_queue,
            )
            for _ in range(runs)
        ]

    return in_temporal(fakes, scenario)


def setup_comments(
    comments: list[Comment], batch: ReplyBatch, memory: FakeMemory | None = None
) -> FakeDeps:
    fakes = setup(OTHER_CHARACTER, batch, memory=memory)
    fakes.platform.comments = comments
    return fakes


# --- Pure logic ---


def test_select_candidates_ranks_by_likes_then_recency_and_limits() -> None:
    old_popular = human_comment("a", likes=9, minutes_ago=60)
    new_tied = human_comment("b", likes=3, minutes_ago=1)
    old_tied = human_comment("c", likes=3, minutes_ago=30)
    unpopular = human_comment("d", likes=0)
    agent = human_comment("e", likes=50, agent=True)
    replied = human_comment("f", likes=40)

    selected = select_candidates(
        [unpopular, old_tied, agent, new_tied, replied, old_popular],
        replied=frozenset({replied.comment_id}),
        limit=3,
    )
    assert selected == (old_popular, new_tied, old_tied)


@pytest.mark.parametrize(
    ("replies_last_24h", "expected"), [(0, 5), (47, 3), (50, 0), (60, 0)]
)
def test_reply_budget(replies_last_24h: int, expected: int) -> None:
    assert reply_budget(EngagementConfig(), replies_last_24h) == expected


def test_check_drafts_drops_with_reasons() -> None:
    comments = [human_comment(str(i)) for i in range(7)]
    ids = [c.comment_id for c in comments]
    drafts = [
        ReplyDraft(comment_id=ids[0], text="So glad it helped!"),
        ReplyDraft(comment_id=ids[0], text="Another one for the same comment"),
        ReplyDraft(comment_id=ids[1], text="   "),
        ReplyDraft(comment_id=ids[2], text="Full recipe at https://example.com"),
        ReplyDraft(comment_id=ids[3], text="grab it on nova.co today"),
        ReplyDraft(comment_id=ids[4], text="thanks SO much!!"),
        ReplyDraft(comment_id=uuid4(), text="Who are you again?"),
        ReplyDraft(comment_id=ids[5], text="Try it with lime next time"),
        ReplyDraft(comment_id=ids[6], text="Over budget but fine"),
    ]

    accepted, dropped = check_drafts(drafts, comments, ["Thanks so much"], budget=2)

    assert [d.comment_id for d in accepted] == [ids[0], ids[5]]
    assert [d.reason for d in dropped] == [
        "second reply to the same comment",
        "empty reply",
        "contains a URL",
        "contains a URL",
        "duplicate of a recent reply",
        "not a candidate comment",
        "over the reply budget",
    ]


# --- EngagementWorkflow ---


def test_tick_cap_publishes_at_most_max_replies_per_tick() -> None:
    comments = [human_comment(f"comment {i}", likes=i) for i in range(8)]
    fakes = setup_comments(comments, drafts_for(comments))

    [result] = engage(fakes)

    assert result.budget == 5
    assert len(result.replied_to) == 5
    assert len(fakes.platform.published_replies) == 5
    assert len(fakes.memory.replies) == 5
    assert [d.reason for d in result.dropped] == ["over the reply budget"] * 3
    assert fakes.llm.tiers(ReplyBatch) == {"cheap"}
    assert "at most 5" in fakes.llm.prompts(ReplyBatch)[0]


def test_daily_cap_counts_replies_from_memory() -> None:
    memory = FakeMemory(
        replies=[reply_record(f"r{i}", hours_ago=0) for i in range(REPLIES_PER_DAY - 1)]
    )
    comments = [human_comment(f"comment {i}") for i in range(5)]
    fakes = setup_comments(comments, drafts_for(comments), memory=memory)

    [result] = engage(fakes, config=EngagementConfig(max_replies_per_post_per_day=100))

    # REPLIES_PER_DAY a day at most (ADR 0058), and the day's budget is released through the day.
    assert result.budget <= 1
    assert len(fakes.platform.published_replies) <= 1


def test_daily_cap_reached_skips_llm_and_leaves_the_comment_for_later() -> None:
    memory = FakeMemory(
        replies=[reply_record(f"r{i}", hours_ago=0) for i in range(REPLIES_PER_DAY)]
    )
    comments = [human_comment("hi")]
    fakes = setup_comments(comments, drafts_for(comments), memory=memory)

    [result] = engage(fakes, config=EngagementConfig(max_replies_per_post_per_day=100))

    assert result.budget == 0
    assert fakes.llm.count(ReplyBatch) == 0
    assert fakes.platform.published_replies == []
    assert fakes.memory.cursor is None  # nothing is skipped for good: no cursor


def test_replies_older_than_24h_do_not_count_toward_daily_cap() -> None:
    memory = FakeMemory(
        replies=[reply_record(f"r{i}", hours_ago=30) for i in range(50)]
    )
    comments = [human_comment("hi")]
    fakes = setup_comments(comments, drafts_for(comments), memory=memory)

    [result] = engage(fakes)

    assert result.budget == 5
    assert len(result.replied_to) == 1


def test_agent_comments_are_skipped() -> None:
    human = human_comment("Love the recipe", likes=1)
    agent = human_comment("Collab? Check my profile", likes=99, agent=True)
    fakes = setup_comments([human, agent], drafts_for([human, agent]))

    [result] = engage(fakes)

    assert result.read == 1
    assert "Collab?" not in fakes.llm.prompts(ReplyBatch)[0]
    assert result.replied_to == (human.comment_id,)
    assert [(d.comment_id, d.reason) for d in result.dropped] == [
        (agent.comment_id, "not a candidate comment")
    ]


def test_already_replied_comments_are_skipped() -> None:
    answered = human_comment("Answered already", likes=10)
    fresh = human_comment("New question", likes=1)
    old_reply = reply_record("Done!", hours_ago=30).model_copy(
        update={"comment_id": answered.comment_id}
    )
    fakes = setup_comments(
        [answered, fresh],
        drafts_for([answered, fresh]),
        memory=FakeMemory(replies=[old_reply]),
    )

    [result] = engage(fakes)

    before, to_answer = fakes.llm.prompts(ReplyBatch)[0].split("Comments (JSON)")
    assert "Answered already" not in to_answer
    # What was said before is shown, so the genial knows what a person means.
    assert "Answered already" in before and "Done!" in before
    assert result.replied_to == (fresh.comment_id,)


def test_failed_checks_are_dropped_not_retried() -> None:
    comments = [human_comment(f"c{i}") for i in range(4)]
    batch = ReplyBatch(
        replies=(
            ReplyDraft(comment_id=comments[0].comment_id, text="Recipe: www.nova.ai/x"),
            ReplyDraft(comment_id=comments[1].comment_id, text=""),
            ReplyDraft(comment_id=comments[2].comment_id, text="Thanks so much!"),
            ReplyDraft(comment_id=comments[3].comment_id, text="Add chili flakes!"),
        )
    )
    memory = FakeMemory(replies=[reply_record("thanks so much", hours_ago=3)])
    fakes = setup_comments(comments, batch, memory=memory)

    [result] = engage(fakes)

    assert result.replied_to == (comments[3].comment_id,)
    assert {d.reason for d in result.dropped} == {
        "contains a URL",
        "empty reply",
        "duplicate of a recent reply",
    }
    assert fakes.llm.count(ReplyBatch) == 1
    [published] = fakes.platform.published_replies
    assert published.text == "Add chili flakes!"
    assert (
        published.idempotency_key
        == f"{OTHER_CHARACTER.core.id}:{comments[3].comment_id}"
    )


def test_comments_over_the_cap_are_read_again_at_the_next_tick() -> None:
    comments = [human_comment(f"c{i}", likes=i) for i in range(8)]
    fakes = setup_comments(comments, drafts_for(comments))

    # (the test server skips time between runs: a window long enough to span it)
    config = EngagementConfig(unanswered_window_hours=24 * 365 * 30)
    first, second = engage(fakes, runs=2, config=config)

    # How many a tick may answer depends on the time of day (the budget is released
    # through the day, ADR 0031): never more than 5, and always at least one.
    assert 1 <= len(first.replied_to) <= 5
    # The rest are still unanswered: they are read again, not lost.
    assert second.read == 8 - len(first.replied_to)
    assert len(fakes.platform.published_replies) == len(first.replied_to) + len(
        second.replied_to
    )
    assert fakes.memory.cursor is None


def test_published_replies_are_recorded_in_memory() -> None:
    comment = human_comment("Can I use tofu?")
    fakes = setup_comments([comment], drafts_for([comment]))

    before = datetime.now(UTC)
    engage(fakes)
    after = datetime.now(UTC)

    [record] = fakes.memory.replies
    [published] = fakes.platform.published_replies
    assert record.reply_id == published.reply_id
    assert record.comment_id == comment.comment_id
    assert record.post_id == comment.post_id
    # replied_at is workflow.now() on the test server: within the run, give or take
    # clock skew between the server process and this one (independent of run time).
    skew = timedelta(seconds=5)
    assert before - skew <= record.replied_at <= after + skew


def test_budget_exceeded_skips_replies_and_answers_them_at_a_later_tick() -> None:
    comments = [human_comment("Can I freeze it?")]
    fakes = setup_comments(comments, drafts_for(comments))
    fakes.llm.errors[ReplyBatch] = BudgetExceeded("persona daily budget: used up")

    [skipped] = engage(fakes)
    assert skipped.skipped == "persona daily budget: used up"
    assert fakes.llm.count(ReplyBatch) == 1  # not retried
    assert fakes.platform.published_replies == []

    fakes.llm.errors.clear()  # a new day
    [later] = engage(fakes)
    assert later.replied_to == (comments[0].comment_id,)


def test_the_daily_budget_is_released_through_the_day() -> None:
    from datetime import UTC, datetime

    from genai_social.agents.reasoning.engagement import spread_budget

    config = EngagementConfig()

    def at(hour: int, minute: int = 0) -> datetime:
        return datetime(2026, 12, 7, hour, minute, tzinfo=UTC)

    assert spread_budget(config, at(0), 0) == 1  # one at the start of the day
    assert spread_budget(config, at(0), 1) == 0
    assert spread_budget(config, at(12), 0) == config.max_replies_per_tick
    assert spread_budget(config, at(12), 14) == 2  # 16 released by noon (of 30)
    assert spread_budget(config, at(12), 5) == config.max_replies_per_tick
    assert spread_budget(config, at(23, 59), REPLIES_PER_DAY) == 0  # never over the cap
    assert spread_budget(config, at(23, 59), REPLIES_PER_DAY - 1) == 1


@pytest.fixture(autouse=True)
def _always_midday(monkeypatch: pytest.MonkeyPatch) -> None:
    """The day's reply budget is released through the day (ADR 0031): these tests run
    at noon UTC whatever time it really is."""
    from genai_social.agents.reasoning import engagement
    from genai_social.agents.workflows import engagement_activities

    def at_noon(config: EngagementConfig, now: datetime, today: int) -> int:
        return engagement.spread_budget(config, now.replace(hour=12, minute=0), today)

    monkeypatch.setattr(engagement_activities, "spread_budget", at_noon)
