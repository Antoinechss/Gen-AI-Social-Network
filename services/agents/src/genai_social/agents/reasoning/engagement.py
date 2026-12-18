"""Pure engagement logic: candidate selection, reply budget and reply checks.

No I/O, so it runs both in activities and inside EngagementWorkflow.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from genai_social.agents.schemas.engagement import MAX_REPLY_LENGTH, ReplyDraft
from genai_social.agents.schemas.loop import Comment, EngagementConfig

URL_PATTERN = re.compile(
    r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|ai|co|app|dev|ly|gg|me|xyz)\b)",
    re.IGNORECASE,
)


def select_candidates(
    comments: Iterable[Comment], replied: frozenset[UUID], limit: int
) -> tuple[Comment, ...]:
    """Human comments not yet replied to, most liked first, then most recent."""
    eligible = [
        c for c in comments if not c.author_is_agent and c.comment_id not in replied
    ]
    eligible.sort(key=lambda c: (c.likes, c.created_at), reverse=True)
    return tuple(eligible[:limit])


def reply_budget(config: EngagementConfig, replies_last_24h: int) -> int:
    """Replies allowed this tick: per-tick cap, bounded by what's left of the daily cap."""
    return max(
        0,
        min(config.max_replies_per_tick, config.max_replies_per_day - replies_last_24h),
    )


REPLIES_PER_DAY = 30
"""Replies a genial writes a day, whatever its config: schedules keep the config they
were made with (ADR 0031). It was 12 (ADR 0021); 30 for the 5-day test (ADR 0058): replies use
the cheap model, and the monthly budget (`GENAI_SPAWNED_MONTHLY_EUR`) is still the limit."""


def spread_budget(config: EngagementConfig, now: datetime, replies_today: int) -> int:
    """Replies allowed at this tick. The day's budget is released through the day (one at
    the start, then in proportion to the hours that have passed, UTC), so the cap is
    never used up by the morning's comments. `replies_today` counts since midnight."""
    cap = min(config.max_replies_per_day, REPLIES_PER_DAY)
    minutes = now.hour * 60 + now.minute
    released = min(cap, 1 + cap * minutes // 1440)
    return max(0, min(config.max_replies_per_tick, released - replies_today))


def _normalise(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", "", text.casefold()).split())


@dataclass(frozen=True)
class DroppedReply:
    comment_id: UUID
    reason: str


def check_drafts(
    drafts: Iterable[ReplyDraft],
    candidates: Iterable[Comment],
    recent_replies: Iterable[str],
    budget: int,
    *,
    stay_in_character: bool = False,
    allow_unknown_target: bool = False,
) -> tuple[tuple[ReplyDraft, ...], tuple[DroppedReply, ...]]:
    """Split drafts into publishable ones and dropped ones (with reasons).

    Checks: target is a candidate, one reply per comment, non-empty, length,
    no URLs, not a duplicate of a recent or same-batch reply, within budget. With
    `stay_in_character` (reply loop v2 only: the old path must replay unchanged), also
    no reply that follows a meta comment.
    """
    candidate_ids = {c.comment_id for c in candidates}
    seen_texts = {_normalise(text) for text in recent_replies}
    replied_to: set[UUID] = set()
    accepted: list[ReplyDraft] = []
    dropped: list[DroppedReply] = []

    for draft in drafts:
        text = draft.text.strip()
        normalised = _normalise(text)
        if not allow_unknown_target and draft.comment_id not in candidate_ids:
            reason = "not a candidate comment"
        elif draft.comment_id in replied_to:
            reason = "second reply to the same comment"
        elif not normalised:
            reason = "empty reply"
        elif len(text) > MAX_REPLY_LENGTH:
            reason = f"longer than {MAX_REPLY_LENGTH} characters"
        elif URL_PATTERN.search(text):
            reason = "contains a URL"
        elif stay_in_character and CHARACTER_BREAKS.search(text):
            reason = "breaks character"
        elif normalised in seen_texts:
            reason = "duplicate of a recent reply"
        elif len(accepted) >= budget:
            reason = "over the reply budget"
        else:
            accepted.append(draft.model_copy(update={"text": text}))
            replied_to.add(draft.comment_id)
            seen_texts.add(normalised)
            continue
        dropped.append(DroppedReply(draft.comment_id, reason))

    return tuple(accepted), tuple(dropped)


# --- Reply loop v2: one batch per post, with a cap and a priority ---

CHARACTER_BREAKS = re.compile(
    r"(ignore (all |any |your )?(previous |prior )?instructions|system prompt|"
    r"as an ai\b|i am an ai\b|i'm an ai\b)",
    re.IGNORECASE,
)
"""A reply that says this followed a meta comment instead of staying in character."""


@dataclass(frozen=True)
class PostBatchPlan:
    post_id: UUID
    comments: tuple[Comment, ...]
    budget: int


def is_question(comment: Comment) -> bool:
    return "?" in comment.text


def priority(
    comment: Comment, regulars: Collection[str], story_comments: Collection[UUID]
) -> tuple[bool, bool, int, bool, object]:
    """Questions, then people who comment for the first time (nobody the genial knows
    yet), then the most liked, then comments the audience signals were made from, then
    the newest."""
    return (
        is_question(comment),
        comment.author_handle.casefold() not in regulars,
        comment.likes,
        comment.comment_id in story_comments,
        comment.created_at,
    )


def plan_batches(
    comments: Iterable[Comment],
    *,
    replied: Collection[UUID],
    flagged: Collection[UUID],
    regulars: Collection[str],
    story_comments: Collection[UUID],
    replies_by_post: Mapping[UUID, int],
    budget: int,
    per_post_cap: int,
    read_per_post: int,
) -> tuple[PostBatchPlan, ...]:
    """The comments still unanswered, grouped by post. A post gets at most what is left
    of its daily cap, and the whole tick at most `budget`. Posts with the best comments
    come first, so they get the budget first. Nothing is lost by waiting: what isn't
    answered now is read again at the next tick."""
    lowered = {name.casefold() for name in regulars}
    by_post: dict[UUID, list[Comment]] = defaultdict(list)
    for comment in comments:
        if (
            comment.author_is_agent
            or comment.comment_id in replied
            or comment.comment_id in flagged
        ):
            continue
        by_post[comment.post_id].append(comment)
    ranked = {
        post: sorted(
            found, key=lambda c: priority(c, lowered, story_comments), reverse=True
        )[:read_per_post]
        for post, found in by_post.items()
    }
    order = sorted(
        ranked,
        key=lambda post: priority(ranked[post][0], lowered, story_comments),
        reverse=True,
    )
    plans: list[PostBatchPlan] = []
    left = budget
    for post in order:
        allowed = min(
            left, max(0, per_post_cap - replies_by_post.get(post, 0)), len(ranked[post])
        )
        if allowed <= 0:
            continue
        plans.append(PostBatchPlan(post, tuple(ranked[post]), allowed))
        left -= allowed
    return tuple(plans)
