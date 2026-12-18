"""Quality signals (completion, saves, like ratio) and the prompts that use them."""

from datetime import UTC, datetime
from uuid import uuid4

from genai_social.agents.reasoning.signals import HEADER, PRIORITIES, quality_signals
from genai_social.agents.schemas.loop import (
    MediaType,
    Observation,
    PostMetrics,
    PostPlan,
    Reflection,
)
from tests.helpers import OTHER_CHARACTER, run, setup

NOW = datetime(2026, 11, 27, tzinfo=UTC)


def metrics(
    topic: str,
    likes: int = 0,
    dislikes: int = 0,
    saves: int = 0,
    *,
    format: MediaType = "image",
    views: int = 1000,
    watch_time: float | None = 3.0,
    completion: float | None = None,
) -> PostMetrics:
    return PostMetrics(
        post_id=uuid4(),
        format=format,
        topic=topic,
        published_at=NOW,
        views=views,
        likes=likes,
        dislikes=dislikes,
        comments=0,
        saves=saves,
        shares=0,
        avg_watch_time_s=watch_time,
        completion_rate=completion,
    )


def ranking(*posts: PostMetrics) -> list[str]:
    """Topics, in the order the signals list them."""
    lines = quality_signals(posts).splitlines()
    return [line.split("'")[1] for line in lines if line.startswith("- '")]


def test_images_are_ranked_by_saves_then_like_ratio_with_totals() -> None:
    text = quality_signals(
        [
            metrics("viral but disliked", likes=50, dislikes=50, saves=1),
            metrics("saved a lot", likes=9, dislikes=1, saves=40),
            metrics("no votes", saves=1, watch_time=None),
        ]
    )
    assert text.splitlines() == [
        HEADER,
        "Images, best first:",
        (
            "- 'saved a lot' (image): 40 saves, like ratio 90% "
            "(9 likes / 1 dislikes), average watch time 3.0 s, 1000 views"
        ),
        (
            "- 'viral but disliked' (image): 1 saves, like ratio 50% "
            "(50 likes / 50 dislikes), average watch time 3.0 s, 1000 views"
        ),
        (
            "- 'no votes' (image): 1 saves, like ratio n/a "
            "(0 likes / 0 dislikes), average watch time n/a, 1000 views"
        ),
        "- overall: video completion n/a, 42 saves, like ratio 54% across 3 posts",
    ]


def test_videos_are_ranked_by_completion_then_saves_then_like_ratio() -> None:
    def video(
        topic: str, completion: float | None, saves: int, likes: int
    ) -> PostMetrics:
        return metrics(topic, likes, 10, saves, format="video", completion=completion)

    assert ranking(
        video("no views yet", None, 0, 0),
        video("nobody finished", 0.0, 99, 99),
        video("fewer saves", 0.5, 3, 99),
        video("worse ratio", 0.5, 4, 1),
        video("better ratio", 0.5, 4, 50),
        video("most completed", 0.8, 0, 0),
    ) == [
        "most completed",
        "better ratio",
        "worse ratio",
        "fewer saves",
        "nobody finished",
        "no views yet",
    ]


def test_videos_and_images_are_not_compared() -> None:
    text = quality_signals(
        [
            metrics("a photo", saves=50),
            metrics("a clip", saves=1, format="video", completion=0.25, watch_time=1.5),
        ]
    )
    assert text.splitlines()[1:5] == [
        "Videos, best first:",
        (
            "- 'a clip' (video): completion 25%, 1 saves, like ratio n/a "
            "(0 likes / 0 dislikes), average watch time 1.5 s, 1000 views"
        ),
        "Images, best first:",
        (
            "- 'a photo' (image): 50 saves, like ratio n/a "
            "(0 likes / 0 dislikes), average watch time 3.0 s, 1000 views"
        ),
    ]


def test_overall_completion_is_weighted_by_views() -> None:
    text = quality_signals(
        [
            metrics("one lucky view", format="video", views=1, completion=1.0),
            metrics("many views", format="video", views=99, completion=0.2),
            metrics("no views", format="video", views=0, watch_time=None),
            metrics("a photo", views=5000),
        ]
    )
    assert "overall: video completion 21%" in text  # not 60%


def test_no_posts_yet() -> None:
    assert quality_signals([]) == f"{HEADER}\n- no published posts yet"


def test_reflect_and_plan_prompts_surface_quality_signals() -> None:
    fakes = setup(OTHER_CHARACTER, likes=True)
    post = metrics(
        "lentil soup",
        likes=30,
        dislikes=10,
        saves=12,
        format="video",
        watch_time=4.5,
        completion=0.62,
    )
    fakes.platform.observation = Observation(
        recent_posts=(post,),
        top_comments=(),
        trending_topics=(),
        observed_at=NOW,
    )

    run(OTHER_CHARACTER, fakes)

    line = (
        "'lentil soup' (video): completion 62%, 12 saves, like ratio 75% "
        "(30 likes / 10 dislikes), average watch time 4.5 s"
    )
    [reflect_prompt] = fakes.llm.prompts(Reflection)
    [plan_prompt] = fakes.llm.prompts(PostPlan)
    for prompt in (reflect_prompt, plan_prompt):
        assert HEADER in prompt and line in prompt
    assert f"Judge quality by {PRIORITIES}" in reflect_prompt
    for field in ('"like_ratio":0.75', '"completion_rate":0.62'):
        assert field in reflect_prompt  # also in the Observation JSON
    assert "earned high completion (videos), saves and a high like ratio" in plan_prompt
