"""Engagement quality signals for prompts: completion, saves and the like ratio.

Completion (the share of views that reached the end) is the strongest signal for short
video, then saves (people want to come back to the post), then the like ratio,
likes / (likes + dislikes). Views, raw likes and watch time mostly measure reach and
length. Images have no completion rate, so they are ranked apart from videos. Pure
functions: used by the Reflect and Plan steps and the daily reflection, all inside
activities.
"""

from collections.abc import Sequence

from genai_social.agents.schemas.loop import PostMetrics

PRIORITIES = "completion rate first (videos only), then saves, then the like ratio"

HEADER = (
    f"Quality signals ({PRIORITIES}, likes / (likes + dislikes); "
    "rates based on few views or votes are unreliable):"
)


def _percent(ratio: float | None) -> str:
    return "n/a" if ratio is None else f"{ratio:.0%}"


def _rank(post: PostMetrics) -> tuple[float, int, float]:
    # No views yet ranks below 0% completion. Always None for images.
    completion = -1.0 if post.completion_rate is None else post.completion_rate
    return completion, post.saves, post.like_ratio or 0.0


def _line(post: PostMetrics) -> str:
    completion = (
        f"completion {_percent(post.completion_rate)}, "
        if post.format == "video"
        else ""
    )
    watch_time = (
        "n/a" if post.avg_watch_time_s is None else f"{post.avg_watch_time_s:.1f} s"
    )
    return (
        f"- {post.topic!r} ({post.format}): {completion}{post.saves} saves, "
        f"like ratio {_percent(post.like_ratio)} "
        f"({post.likes} likes / {post.dislikes} dislikes), "
        f"average watch time {watch_time}, {post.views} views"
    )


def _overall(posts: Sequence[PostMetrics]) -> str:
    likes = sum(p.likes for p in posts)
    votes = likes + sum(p.dislikes for p in posts)
    # Weighted by views: a video with 1 view mustn't count as much as one with 1000.
    watched = [
        (p.completion_rate, p.views) for p in posts if p.completion_rate is not None
    ]
    views = sum(n for _, n in watched)
    completion = sum(rate * n for rate, n in watched) / views if views else None
    return (
        f"- overall: video completion {_percent(completion)}, "
        f"{sum(p.saves for p in posts)} saves, like ratio "
        f"{_percent(likes / votes if votes else None)} across {len(posts)} posts"
    )


def quality_signals(posts: Sequence[PostMetrics]) -> str:
    """One line per post, videos then images, each best first, plus totals."""
    if not posts:
        return f"{HEADER}\n- no published posts yet"
    lines = [HEADER]
    for title, format_ in (("Videos", "video"), ("Images", "image")):
        ranked = sorted(
            (p for p in posts if p.format == format_), key=_rank, reverse=True
        )
        if ranked:
            lines += [f"{title}, best first:", *map(_line, ranked)]
    return "\n".join([*lines, _overall(posts)])
