"""Events and views of devices without an account are kept for a limited time (ADR 0061).

Those older than `API_ANONYMOUS_USAGE_DAYS` (whole UTC days) are summed into `event_days` and
`view_days`, then deleted, in one statement each, so a row is counted once or not at all.
Rows of an account (`user_id` set, which includes what a device did before the account) are
never touched here: they go with the account.
"""

import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import text

from platform_api.context import Services

logger = logging.getLogger("platform_api.retention")

# A view is watched to the end from here: the same number as genai_social.db.metrics.COMPLETED,
# so the totals that count the daily sums agree with the ones that count the rows.
COMPLETED = 0.9

_EVENTS = text(
    """
    WITH gone AS (
        DELETE FROM platform.events
        WHERE user_id IS NULL AND occurred_at < :cutoff
        RETURNING kind, device_id, (occurred_at AT TIME ZONE 'UTC')::date AS day
    )
    INSERT INTO platform.event_days (day, kind, events, devices)
    SELECT day, kind, count(*), count(DISTINCT device_id) FROM gone GROUP BY day, kind
    ON CONFLICT (day, kind) DO UPDATE SET
        events = event_days.events + excluded.events,
        devices = event_days.devices + excluded.devices
    """
)

_VIEWS = text(
    """
    WITH gone AS (
        DELETE FROM platform.views
        WHERE user_id IS NULL AND created_at < :cutoff
        RETURNING post_id, watch_time_ms, completion,
                  (created_at AT TIME ZONE 'UTC')::date AS day
    )
    INSERT INTO platform.view_days (day, post_id, views, watch_time_ms, completed)
    SELECT day, post_id, count(*), sum(watch_time_ms),
           count(*) FILTER (WHERE completion >= :completed)
    FROM gone GROUP BY day, post_id
    ON CONFLICT (day, post_id) DO UPDATE SET
        views = view_days.views + excluded.views,
        watch_time_ms = view_days.watch_time_ms + excluded.watch_time_ms,
        completed = view_days.completed + excluded.completed
    """
)


def cutoff(days: int, now: datetime | None = None) -> datetime:
    """The start of the UTC day `days` days ago: whole days go, never part of one."""
    day = (now or datetime.now(UTC)).astimezone(UTC).date() - timedelta(days=days)
    return datetime.combine(day, time.min, UTC)


async def sweep(services: Services) -> int:
    """Sum up and delete the old events and views of devices without an account. Returns
    how many daily rows it wrote or added to. A device's events that arrive late for a day
    already summed up are added to it, and its device is counted again."""
    when = cutoff(services.settings.anonymous_usage_days)
    async with services.sessions() as session:
        events = await session.execute(_EVENTS, {"cutoff": when})
        views = await session.execute(_VIEWS, {"cutoff": when, "completed": COMPLETED})
        await session.commit()
    written = int(events.rowcount) + int(views.rowcount)  # type: ignore[attr-defined]
    if written:
        logger.info("summed up old anonymous usage into %d daily rows", written)
    return written
