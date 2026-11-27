"""Engagement quality signals for prompts: saves and the like/dislike ratio.

Saves are the strongest quality signal (people want to come back to the post),
then the like ratio, likes / (likes + dislikes). Views and raw likes mostly
measure reach. Pure functions: used by the Reflect and Plan steps and the daily
reflection, all inside activities.
"""

from collections.abc import Sequence

from genai_social.agents.schemas.loop import PostMetrics

HEADER = (
    "Quality signals (saves are the strongest; then the like ratio, "
    "likes / (likes + dislikes)):"
)


def _ratio(ratio: float | None) -> str:
    return "n/a" if ratio is None else f"{ratio:.0%}"


def quality_signals(posts: Sequence[PostMetrics]) -> str:
    """One line per post, best first (most saves, then highest like ratio), plus
    totals across the posts."""
    if not posts:
        return f"{HEADER}\n- no published posts yet"
    ranked = sorted(posts, key=lambda p: (p.saves, p.like_ratio or 0.0), reverse=True)
    lines = [HEADER]
    lines += [
        f"- {p.topic!r} ({p.format}): {p.saves} saves, like ratio "
        f"{_ratio(p.like_ratio)} ({p.likes} likes / {p.dislikes} dislikes), "
        f"{p.views} views"
        for p in ranked
    ]
    likes = sum(p.likes for p in posts)
    dislikes = sum(p.dislikes for p in posts)
    overall = likes / (likes + dislikes) if likes + dislikes else None
    lines.append(
        f"- overall: {sum(p.saves for p in posts)} saves, like ratio "
        f"{_ratio(overall)} across {len(posts)} posts"
    )
    return "\n".join(lines)
