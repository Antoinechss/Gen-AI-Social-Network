"""The Today page (issue #103): what needs a person right now, and what happened since
midnight UTC. Read-only: it counts rows, it changes nothing.

Everything here is a count over the day (UTC, like the budgets) or what is waiting. A
number the database can't give yet (canon conflicts) is shown as "not measured", never as
zero."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from sqlalchemy import and_, cast, func, select
from sqlalchemy.dialects.postgresql import JSONPATH

from genai_social.admin.costs import Spending
from genai_social.agents.reasoning.canon import CONFLICT_STEP
from genai_social.db.agent_tables import CostEventRow, DecisionTraceRow
from genai_social.db.api_tables import (
    ModerationItemRow,
    ReportRow,
    RestrictionRow,
    UserRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import (
    AgentRelationshipRow,
    CommentRow,
    PostRow,
)
from genai_social.db.spawn_tables import SpawnRow
from genai_social.generation.jobs import PostgresGenerationStore
from genai_social.llm.budget import day_start

CONFLICT_WINDOW = timedelta(days=7)
GENERATION_WINDOW = timedelta(hours=24)
STALE_AFTER = timedelta(hours=12)
"""A post waiting for review this long is flagged (a run only expires one after 72 h)."""

Level = Literal["ok", "close", "reached"]


@dataclass(frozen=True)
class Today:
    since: datetime
    """Midnight UTC: what the counts start from."""
    waiting_for_review: int
    oldest_waiting_since: datetime | None
    posts_published: int
    human_comments: int
    agent_comments: int
    new_users: int
    relationships_changed: int
    failed_runs: int
    """Post runs that ended as a failure today, each counted once (the distinct runs of
    the cost events tagged `failed`, like the Costs page). Only runs that made a paid call
    today are seen: one that failed before any is not measured."""
    moderation_queued: int
    """Human texts published and waiting for an admin (queued by the judge)."""
    moderation_pending: int
    """Published while the judge was down, not judged yet."""
    reports_waiting: int
    """Reported comments, usernames and posts that wait for a decision, each once."""
    appeals_waiting: int
    canon_conflicts: int = 0
    """Facts of published posts that conflicted with canon in the last 7 days."""
    generation_failed: int = 0
    """Paid jobs (a post's or a spawn's image, video, voice, music) that failed in the last 24 hours."""
    generation_stuck: int = 0
    """Paid jobs queued or running longer than expected for their kind, now."""
    angles_too_close: int = 0
    """Spawned genials with an angle that is still almost the same as its front after its
    one redraw (`spawn.redo_angles` draws it again)."""


@dataclass(frozen=True)
class Alert:
    level: Level
    text: str
    href: str | None = None


class TodayStore(Protocol):
    async def today(self, now: datetime) -> Today: ...


class PostgresTodayStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def today(self, now: datetime) -> Today:
        since = day_start(now)
        async with self._sessions() as session:

            async def count(column, *where) -> int:  # type: ignore[no-untyped-def]
                return int(
                    await session.scalar(select(func.count(column)).where(*where)) or 0
                )

            pending_posts = PostRow.status == "pending_review"
            waiting = await count(PostRow.id, pending_posts)
            oldest = await session.scalar(
                select(func.min(PostRow.created_at)).where(pending_posts)
            )
            comments = and_(
                CommentRow.created_at >= since, CommentRow.deleted_at.is_(None)
            )
            watched = await PostgresGenerationStore(self._sessions).jobs(
                now, since=now - GENERATION_WINDOW
            )
            return Today(
                since=since,
                generation_failed=sum(1 for j in watched if j.status == "failed"),
                generation_stuck=sum(1 for j in watched if j.stuck),
                angles_too_close=await count(
                    SpawnRow.id,
                    func.jsonb_path_exists(
                        SpawnRow.state,
                        cast("$.angles[*] ? (@.too_close == true)", JSONPATH),
                    ),
                ),
                waiting_for_review=waiting,
                oldest_waiting_since=oldest,
                posts_published=await count(
                    PostRow.id,
                    PostRow.status == "published",
                    PostRow.published_at >= since,
                ),
                human_comments=await count(
                    CommentRow.id, comments, CommentRow.author_is_agent.is_(False)
                ),
                agent_comments=await count(
                    CommentRow.id, comments, CommentRow.author_is_agent.is_(True)
                ),
                new_users=await count(UserRow.id, UserRow.created_at >= since),
                relationships_changed=await count(
                    AgentRelationshipRow.persona_id,
                    AgentRelationshipRow.updated_at >= since,
                ),
                failed_runs=await count(
                    func.distinct(CostEventRow.run_id),
                    CostEventRow.ts >= since,
                    CostEventRow.outcome == "failed",
                    CostEventRow.demo.is_(False),
                ),
                moderation_queued=await count(
                    ModerationItemRow.id, ModerationItemRow.tier == "queue"
                ),
                moderation_pending=await count(
                    ModerationItemRow.id, ModerationItemRow.tier == "pending"
                ),
                reports_waiting=await count(
                    func.distinct(ReportRow.target_id),
                    ReportRow.status == "received",
                    # Old reports of suggested genials (a feature that is gone) can't be
                    # decided: they never wait.
                    ReportRow.target_type != "suggestion",
                ),
                appeals_waiting=await count(
                    RestrictionRow.id, RestrictionRow.appeal_status == "open"
                ),
                canon_conflicts=await count(
                    DecisionTraceRow.id,
                    DecisionTraceRow.step == CONFLICT_STEP,
                    DecisionTraceRow.at >= now - CONFLICT_WINDOW,
                ),
            )


def alerts(today: Today, spending: Spending | None, now: datetime) -> list[Alert]:
    """What needs a look, most serious first. Empty if nothing does."""
    found: list[Alert] = []
    if spending is not None and spending.level != "ok":
        found.append(
            Alert(
                "reached" if spending.level == "reached" else "close",
                f"Today's spend is {spending.share:.0%} of the daily cap.",
                "/costs",
            )
        )
    if today.failed_runs:
        runs = "run" if today.failed_runs == 1 else "runs"
        found.append(
            Alert("reached", f"{today.failed_runs} post {runs} failed today.", "/costs")
        )
    if today.generation_stuck:
        found.append(
            Alert(
                "reached",
                f"{today.generation_stuck} paid job(s) are stuck: queued or running longer than "
                "expected.",
                "/generation",
            )
        )
    if today.angles_too_close:
        found.append(
            Alert(
                "close",
                f"{today.angles_too_close} genial(s) have an angle that still looks like "
                "their front (Side, Full length or Back came back as a copy): draw it again "
                "with `spawn.redo_angles`.",
                "/spawns",
            )
        )
    if today.generation_failed:
        found.append(
            Alert(
                "reached",
                f"{today.generation_failed} paid job(s) failed in the last 24 hours.",
                "/generation",
            )
        )
    if today.moderation_pending:
        found.append(
            Alert(
                "close",
                f"{today.moderation_pending} comment(s) or username(s) were published "
                "while moderation was down and aren't judged yet.",
                "/moderation",
            )
        )
    if today.moderation_queued:
        found.append(
            Alert(
                "close",
                f"{today.moderation_queued} item(s) wait in the moderation queue.",
                "/moderation",
            )
        )
    if today.reports_waiting:
        found.append(
            Alert(
                "close",
                f"{today.reports_waiting} reported item(s) wait for a decision.",
                "/moderation",
            )
        )
    if today.appeals_waiting:
        found.append(
            Alert(
                "close",
                f"{today.appeals_waiting} appeal(s) wait for an answer.",
                "/moderation",
            )
        )
    if today.canon_conflicts:
        found.append(
            Alert(
                "close",
                f"{today.canon_conflicts} new fact(s) conflicted with canon this week: "
                "the old fact was kept.",
                f"/timeline?step={CONFLICT_STEP}",
            )
        )
    since = today.oldest_waiting_since
    if today.waiting_for_review and since and now - since > STALE_AFTER:
        found.append(
            Alert(
                "close",
                f"A post has waited for review for {(now - since).total_seconds() // 3600:.0f} h.",
                "/queue",
            )
        )
    order = {"reached": 0, "close": 1, "ok": 2}
    return sorted(found, key=lambda alert: order[alert.level])
