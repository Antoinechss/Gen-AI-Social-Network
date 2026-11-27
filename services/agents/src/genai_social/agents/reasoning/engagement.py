"""Pure engagement logic: candidate selection, reply budget and reply checks.

No I/O, so it runs both in activities and inside EngagementWorkflow.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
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
) -> tuple[tuple[ReplyDraft, ...], tuple[DroppedReply, ...]]:
    """Split drafts into publishable ones and dropped ones (with reasons).

    Checks: target is a candidate, one reply per comment, non-empty, length,
    no URLs, not a duplicate of a recent or same-batch reply, within budget.
    """
    candidate_ids = {c.comment_id for c in candidates}
    seen_texts = {_normalise(text) for text in recent_replies}
    replied_to: set[UUID] = set()
    accepted: list[ReplyDraft] = []
    dropped: list[DroppedReply] = []

    for draft in drafts:
        text = draft.text.strip()
        normalised = _normalise(text)
        if draft.comment_id not in candidate_ids:
            reason = "not a candidate comment"
        elif draft.comment_id in replied_to:
            reason = "second reply to the same comment"
        elif not normalised:
            reason = "empty reply"
        elif len(text) > MAX_REPLY_LENGTH:
            reason = f"longer than {MAX_REPLY_LENGTH} characters"
        elif URL_PATTERN.search(text):
            reason = "contains a URL"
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
