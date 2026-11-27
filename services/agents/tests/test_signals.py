"""Quality signals (saves, like ratio) and the prompts that surface them."""

from datetime import UTC, datetime
from uuid import uuid4

from genai_social.agents.reasoning.signals import HEADER, quality_signals
from genai_social.agents.schemas.loop import (
    Observation,
    PostMetrics,
    PostPlan,
    Reflection,
)
from tests.helpers import FACELESS, run, setup

NOW = datetime(2026, 11, 27, tzinfo=UTC)


def metrics(topic: str, likes: int, dislikes: int, saves: int) -> PostMetrics:
    return PostMetrics(
        post_id=uuid4(),
        format="image",
        topic=topic,
        published_at=NOW,
        views=1000,
        likes=likes,
        dislikes=dislikes,
        comments=0,
        saves=saves,
        shares=0,
    )


def test_posts_ranked_by_saves_then_like_ratio_with_totals() -> None:
    text = quality_signals(
        [
            metrics("viral but disliked", likes=50, dislikes=50, saves=1),
            metrics("saved a lot", likes=9, dislikes=1, saves=40),
            metrics("no votes", likes=0, dislikes=0, saves=1),
        ]
    )
    assert text.splitlines() == [
        HEADER,
        (
            "- 'saved a lot' (image): 40 saves, like ratio 90% "
            "(9 likes / 1 dislikes), 1000 views"
        ),
        (
            "- 'viral but disliked' (image): 1 saves, like ratio 50% "
            "(50 likes / 50 dislikes), 1000 views"
        ),
        (
            "- 'no votes' (image): 1 saves, like ratio n/a "
            "(0 likes / 0 dislikes), 1000 views"
        ),
        "- overall: 42 saves, like ratio 54% across 3 posts",
    ]


def test_no_posts_yet() -> None:
    assert quality_signals([]) == f"{HEADER}\n- no published posts yet"


def test_reflect_and_plan_prompts_surface_quality_signals() -> None:
    fakes = setup(FACELESS)
    fakes.platform.observation = Observation(
        recent_posts=(metrics("lentil soup", likes=30, dislikes=10, saves=12),),
        top_comments=(),
        trending_topics=(),
        observed_at=NOW,
    )

    run(FACELESS, fakes)

    line = "'lentil soup' (image): 12 saves, like ratio 75% (30 likes / 10 dislikes)"
    [reflect_prompt] = fakes.llm.prompts(Reflection)
    [plan_prompt] = fakes.llm.prompts(PostPlan)
    for prompt in (reflect_prompt, plan_prompt):
        assert HEADER in prompt and line in prompt
    assert '"like_ratio":0.75' in reflect_prompt  # also in the Observation JSON
    assert "earned saves and a high like ratio" in plan_prompt
