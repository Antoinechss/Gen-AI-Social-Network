"""A reply that sounds like the latest ones is drafted again, and never lost (ADR 0053).
Offline."""

import asyncio

from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.models import DraftPostRepliesInput, PostBatch
from tests.helpers import OTHER_CHARACTER, human_comment, setup


def drafted(*texts: str) -> tuple[list[str], list[str]]:
    comments = [human_comment(f"question {n}") for n in range(2)]

    def batch(first: str, second: str) -> ReplyBatch:
        return ReplyBatch(
            replies=(
                ReplyDraft(comment_id=comments[0].comment_id, text=first),
                ReplyDraft(comment_id=comments[1].comment_id, text=second),
            )
        )

    fakes = setup(OTHER_CHARACTER, batch(*texts[:2]))
    fakes.llm.script(batch(*texts[:2]))
    post = PostBatch(post_id=comments[0].post_id, comments=tuple(comments), budget=2)
    request = DraftPostRepliesInput(persona=OTHER_CHARACTER, batch=post)
    result = asyncio.run(EngagementActivities(fakes.deps).draft_post_replies(request))
    return fakes.llm.prompts(ReplyBatch), [r.text for r in result.replies]


def test_replies_that_vary_cost_one_call() -> None:
    prompts, texts = drafted("Come up then.", "Bring a chair.")
    assert len(prompts) == 1 and texts == ["Come up then.", "Bring a chair."]


def test_a_third_reply_that_opens_the_same_way_is_drafted_again() -> None:
    comments = [human_comment(f"question {n}") for n in range(3)]
    batch = ReplyBatch(
        replies=tuple(
            ReplyDraft(comment_id=c.comment_id, text=f"Ha, see you {word}.")
            for c, word in zip(comments, ("now", "later", "never"), strict=True)
        )
    )
    fakes = setup(OTHER_CHARACTER, batch)
    post = PostBatch(post_id=comments[0].post_id, comments=tuple(comments), budget=3)
    request = DraftPostRepliesInput(persona=OTHER_CHARACTER, batch=post)
    result = asyncio.run(EngagementActivities(fakes.deps).draft_post_replies(request))
    assert len(fakes.llm.prompts(ReplyBatch)) == 2
    assert "Don't open with: ha" in fakes.llm.prompts(ReplyBatch)[1]
    # The second draft was no better: the reply stays, without its tired opening.
    assert [r.text for r in result.replies] == [
        "Ha, see you now.",
        "Ha, see you later.",
        "See you never.",
    ]
