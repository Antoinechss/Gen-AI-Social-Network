"""The alert sweep: what failed or is stuck since the last one, told once, to the owner's phone.

It runs inside the spawn dispatcher's housekeeping (`SpawnActivities.reap`, every 10 s, at most one
sweep a minute), so there is no new workflow or schedule. What it tells (docs/decisions/0049):

- a paid job that failed (an image, a video, a voice, a music track, of a post or a spawn);
- a job that is stuck (queued or running longer than expected for its kind);
- a spawn that failed, and an intro that could not be made;
- a post run that failed;
- a genial whose posts were stopped after several dropped in a row;
- a post or an intro waiting in the review queue (`review`, at the default priority: it doesn't
  wake the owner like a failure; `GENAI_ALERTS_REVIEW=false` turns it off).

Each is told ONCE (`agent.alerts_sent`, claimed before sending, released if the send fails so the next
sweep tries again). The first sweep ever only records what already failed (the baseline), so that
turning alerts on never floods the phone with old news; anything older than `lookback_hours` is never
told. At most `max_per_sweep` messages go out in a sweep, then one "and N more". With
`GENAI_ALERTS_DIGEST=daily` one summary goes out each morning. A message has no prompt, no person's text
and no key (see ntfy.py)."""

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.alerts.ntfy import Notifier, Priority
from genai_social.db.agent_tables import (
    AlertSentRow,
    CostEventRow,
    PersonaRow,
    PostStopRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow
from genai_social.db.post_stops import DROPS_IN_A_ROW
from genai_social.db.spawn_tables import SpawnRow
from genai_social.generation.config import MonitorConfig, monitor_config
from genai_social.generation.jobs import GenerationStore, GenJob, needs_a_look

logger = logging.getLogger(__name__)

BASELINE = "baseline"
FAILURES = {
    "looks_failed": "none of the looks passed the check",
    "provider_error": "a provider failed",
    "timed_out": "it took too long",
    "busy": "the spawn pool had no room",
    "cancelled": "it was cancelled",
}


@dataclass(frozen=True)
class Alert:
    key: str
    kind: Literal[
        "job", "stuck", "spawn", "intro", "run", "review", "digest", "more", "test"
    ]
    title: str
    message: str
    path: str
    """The admin page to look at (under GENAI_ADMIN_URL); empty: `link` only."""
    priority: Priority = "high"
    tags: tuple[str, ...] = ("warning",)
    link: str | None = None
    """A whole address to open instead of the admin page (the review page's own setting)."""


@dataclass(frozen=True)
class Waiting:
    """A post or an intro in the review queue: only what an alert may say of it."""

    persona_id: UUID
    media_uri: str
    handle: str | None
    format: str
    is_intro: bool
    created_at: datetime


SHOWN = {"image": "photo", "video": "video"}


def review_alerts(
    waiting: list[Waiting], since: datetime, link: str | None
) -> list[Alert]:
    """One alert per item that entered the queue since `since`, with how many wait in all. No
    caption, prompt or person's text: the kind of post and the handle only. The key is the
    post's media (a submission tried again gets a new id for the same media: told once)."""
    total = len(waiting)
    found = []
    for item in waiting:
        if item.created_at < since:
            continue
        digest = hashlib.sha256(f"{item.persona_id}|{item.media_uri}".encode())
        what = "intro" if item.is_intro else SHOWN.get(item.format, "post")
        found.append(
            Alert(
                key=f"review:{digest.hexdigest()[:32]}",
                kind="review",
                title=f"To review: @{item.handle or 'a genial'}",
                message=f"{what} · {total} waiting in total",
                path="",
                priority="default",
                tags=("eyes",),
                link=link,
            )
        )
    return found


def job_alerts(jobs: list[GenJob], now: datetime, since: datetime) -> list[Alert]:
    found = []
    for job in needs_a_look(jobs):
        if job.stuck:
            # Only a job that became stuck since `since`: older is old news, never told (a job
            # that has been open for hours is on the Generation page, not on the phone).
            if job.started_at + timedelta(seconds=job.expected_s) < since:
                continue
            minutes = job.seconds(now) / 60
            found.append(
                Alert(
                    key=f"stuck:{job.call_id}",
                    kind="stuck",
                    title=f"Stuck: {job.step}",
                    message=(
                        f"{job.who}: a {job.kind} job ({job.model}) has been {job.status} for "
                        f"{minutes:.0f} min, expected about {job.expected_s / 60:.0f}."
                    ),
                    path="/generation",
                    priority="default",
                    tags=("hourglass_flowing_sand",),
                )
            )
        elif job.status == "failed" and job.started_at >= since:
            found.append(
                Alert(
                    key=f"job:{job.call_id}",
                    kind="job",
                    title=f"Failed: {job.step}",
                    message=f"{job.who}: {job.kind} job ({job.model}). {job.error or ''}".strip(),
                    path="/generation",
                    tags=("x",),
                )
            )
    return found


class AlertSweep:
    def __init__(
        self,
        *,
        sessions: Sessions,
        notifier: Notifier,
        generation: GenerationStore,
        config: MonitorConfig | None = None,
        admin_url: str | None = None,
        digest: bool = False,
        review: bool = True,
        review_url: str | None = None,
    ) -> None:
        self._sessions = sessions
        self._notifier = notifier
        self._generation = generation
        self._config = config or monitor_config()
        self._admin = (admin_url or "").rstrip("/")
        self._digest = digest
        self._review = review
        self._review_url = (review_url or "").strip() or None
        self._last: datetime | None = None

    # --- Entry point ---

    async def run(self, now: datetime) -> int:
        """One sweep, at most one a minute (`every_s`). Returns how many messages were sent."""
        rules = self._config.alerts
        if (
            self._last is not None
            and (now - self._last).total_seconds() < rules.every_s
        ):
            return 0
        self._last = now
        since = now - timedelta(hours=rules.lookback_hours)
        events = await self._events(now, since)
        if not await self._primed():
            # The first sweep ever: whatever is already wrong (a failure, a stuck job, a failed
            # spawn, a failed run, of any kind) is recorded and not told, in ONE statement with
            # the baseline mark, so that a restart half way can't leave it half done.
            await self._prime([a.key for a in events])
            logger.info(
                "alerts: baseline kept, %d earlier problem(s) not told", len(events)
            )
            return 0
        sent = 0
        fresh = [a for a in events if await self._claim(a.key, a.kind)]
        for alert in fresh[: rules.max_per_sweep]:
            sent += await self._deliver(alert)
        if len(fresh) > rules.max_per_sweep:
            rest = len(fresh) - rules.max_per_sweep
            sent += await self._deliver(
                Alert(
                    key=f"more:{now.isoformat()}",
                    kind="more",
                    title=f"{rest} more alert(s)",
                    message=(
                        f"{rest} more things failed, are stuck or wait for review: see the "
                        "Generation page."
                    ),
                    path="/generation",
                ),
                claim=True,
            )
        if self._digest and now.hour >= rules.digest_hour_utc:
            sent += await self._send_digest(now)
        return sent

    # --- What happened ---

    async def _events(self, now: datetime, since: datetime) -> list[Alert]:
        jobs = await self._generation.jobs(now, since=now - timedelta(days=2))
        found = job_alerts(jobs, now, since)
        async with self._sessions() as session:
            spawns = (
                await session.execute(
                    select(SpawnRow.id, SpawnRow.name, SpawnRow.status, SpawnRow.failure_reason, SpawnRow.intro_status, SpawnRow.queued_phase, SpawnRow.updated_at)
                    .where(SpawnRow.updated_at >= since)
                )
            ).all()  # fmt: skip
            runs = (
                await session.execute(
                    select(CostEventRow.run_id, func.min(PersonaRow.handle), func.max(CostEventRow.ts))
                    .outerjoin(PersonaRow, PersonaRow.id == CostEventRow.persona_id)
                    .where(
                        CostEventRow.outcome == "failed",
                        CostEventRow.ts >= since,
                        CostEventRow.demo.is_(False),
                        CostEventRow.run_id.is_not(None),
                    )
                    .group_by(CostEventRow.run_id)
                )
            ).all()  # fmt: skip
            stops = (
                await session.execute(
                    select(PostStopRow.persona_id, PersonaRow.handle, PostStopRow.stopped_at)
                    .join(PersonaRow, PersonaRow.id == PostStopRow.persona_id)
                    .where(PostStopRow.stopped_at >= since)
                )
            ).all()  # fmt: skip
        for stop in stops:
            found.append(
                Alert(
                    key=f"posts:{stop.persona_id}:{stop.stopped_at:%Y%m%d%H%M%S}",
                    kind="run",
                    title="Posts stopped",
                    message=(
                        f"@{stop.handle}: {DROPS_IN_A_ROW} posts in a row were dropped, so its "
                        "posts are stopped. Replies go on. When fixed: python -m "
                        f"genai_social.posting resume {stop.handle}"
                    ),
                    path="/agents",
                )
            )
        for spawn in spawns:
            if spawn.status == "failed":
                why = FAILURES.get(spawn.failure_reason or "", "it failed")
                found.append(
                    Alert(
                        key=f"spawn:{spawn.id}",
                        kind="spawn",
                        title="A spawn failed",
                        message=f"{spawn.name}: {why}. The ticket was refunded.",
                        path="/spawns",
                    )
                )
            elif (
                spawn.status == "spawned"
                and spawn.intro_status == "pending"
                and spawn.queued_phase is None
            ):
                found.append(
                    Alert(
                        key=f"intro:{spawn.id}",
                        kind="intro",
                        title="An intro could not be made",
                        message=(
                            f"{spawn.name}: the genial exists and waits without an intro. "
                            "Resume it with spawn.redo_intro (nothing is paid again for the video)."
                        ),
                        path="/spawns",
                    )
                )
        for run_id, handle, _ts in runs:
            found.append(
                Alert(
                    key=f"run:{run_id}",
                    kind="run",
                    title="A post failed",
                    message=f"@{handle or 'a genial'}: a post run failed. See the Costs page.",
                    path="/costs",
                )
            )
        if self._review:  # last: a failure is never crowded out by the queue
            found += review_alerts(await self._waiting(), since, self._review_url)
        return found

    async def _waiting(self) -> list[Waiting]:
        """Every post and intro waiting for review, oldest first."""
        async with self._sessions() as session:
            rows = (
                await session.execute(
                    select(PostRow.persona_id, PostRow.media_uri, PersonaRow.handle, PostRow.format, PostRow.is_intro, PostRow.created_at)
                    .outerjoin(PersonaRow, PersonaRow.id == PostRow.persona_id)
                    .where(PostRow.status == "pending_review")
                    .order_by(PostRow.created_at)
                )
            ).all()  # fmt: skip
        return [Waiting(*row) for row in rows]

    # --- Told once ---

    async def _primed(self) -> bool:
        async with self._sessions() as session:
            return await session.get(AlertSentRow, BASELINE) is not None

    async def _claim(self, key: str, kind: str) -> bool:
        """True if this key was not told yet (and now is): one statement, so that two sweeps
        can't both tell it."""
        async with self._sessions.begin() as session:
            claimed = await session.scalar(
                insert(AlertSentRow)
                .values(key=key, kind=kind[:16])
                .on_conflict_do_nothing(index_elements=["key"])
                .returning(AlertSentRow.key)
            )
        return claimed is not None

    async def _prime(self, keys: list[str]) -> None:
        rows = [{"key": key, "kind": "baseline"} for key in keys]
        rows.append({"key": BASELINE, "kind": "digest"})
        async with self._sessions.begin() as session:
            await session.execute(
                insert(AlertSentRow)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["key"])
            )

    async def _release(self, key: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(AlertSentRow).where(AlertSentRow.key == key))

    async def _deliver(self, alert: Alert, *, claim: bool = False) -> int:
        """Send it; if the service can't be reached, let the next sweep try again."""
        if claim and not await self._claim(alert.key, alert.kind):
            return 0
        page = f"{self._admin}{alert.path}" if self._admin and alert.path else None
        delivered = await self._notifier.send(
            alert.title,
            alert.message,
            link=alert.link or page,
            priority=alert.priority,
            tags=alert.tags,
        )
        if not delivered:
            await self._release(alert.key)
            return 0
        return 1

    # --- The morning summary ---

    async def _send_digest(self, now: datetime) -> int:
        key = f"digest:{now.date().isoformat()}"
        if not await self._claim(key, "digest"):
            return 0
        jobs = await self._generation.jobs(now, since=now - timedelta(hours=24))
        done = sum(1 for j in jobs if j.status == "done")
        failed = sum(1 for j in jobs if j.status == "failed")
        stuck = sum(1 for j in jobs if j.stuck)
        spent = sum((j.cost_usd or Decimal(0) for j in jobs), Decimal(0))
        queue = (
            f" {len(await self._waiting())} waiting for review." if self._review else ""
        )
        delivered = await self._notifier.send(
            "Genials: the last 24 hours",
            f"{done} paid job(s) done, {failed} failed, {stuck} stuck now. Cost about USD {spent:.2f}.{queue}",
            link=f"{self._admin}/generation" if self._admin else None,
            priority="low" if not failed and not stuck else "default",
            tags=("sunrise",),
        )
        if not delivered:
            await self._release(key)
        return int(delivered)
