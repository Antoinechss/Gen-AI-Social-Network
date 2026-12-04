"""Print what each step of a day's runs cost, from the ledger, as Markdown.

    uv run python -m genai_social.admin.step_costs [--day YYYY-MM-DD] [--demo]

Read-only and free. A day is a UTC day (default: today) and takes the calls sent that
day, so a run that goes past midnight only shows its part. Amounts are as billed (USD)
and in euros at GENAI_USD_TO_EUR; a call whose real cost was never known counts at its
worst case, and is shown as unsettled.
"""

import argparse
import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from itertools import groupby

from sqlalchemy import func, select

from genai_social.admin.app import eur_exact, usd
from genai_social.db.agent_tables import CostEventRow as Event
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.costs import on_day_of
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.settings import get_settings

ZERO = Decimal(0)


@dataclass(frozen=True)
class StepCost:
    """The calls of one step of one run, to one model."""

    persona: str | None
    """The handle; None for calls that aren't an agent's (or a deleted persona's)."""
    workflow_id: str | None
    run_id: str | None
    outcome: str | None
    step: str
    category: str
    model: str
    calls: int
    unsettled: int
    cost_usd: Decimal


async def step_costs(sessions: Sessions, day: date, *, demo: bool) -> list[StepCost]:
    """The day's costs, run by run in the order they started, each run's steps in the
    order they were first called."""
    first = func.min(Event.ts)
    run_start = func.min(first).over(
        partition_by=(Event.persona_id, Event.workflow_id, Event.run_id)
    )
    keys = (
        PersonaRow.handle,
        Event.persona_id,
        Event.workflow_id,
        Event.run_id,
        Event.step,
        Event.category,
        Event.model,
    )
    query = (
        select(
            *keys,
            func.max(Event.outcome).label("outcome"),
            func.count().label("calls"),
            func.count().filter(Event.settled_at.is_(None)).label("unsettled"),
            func.sum(Event.cost_usd).label("cost_usd"),
        )
        .outerjoin(PersonaRow, PersonaRow.id == Event.persona_id)
        .where(on_day_of(datetime.combine(day, time(), UTC)), Event.demo.is_(demo))
        .group_by(*keys)
        .order_by(
            run_start,
            Event.persona_id,
            Event.workflow_id,
            Event.run_id,
            first,
            Event.step,
            Event.model,
        )
    )
    async with sessions() as session:
        rows = (await session.execute(query)).all()
    return [
        StepCost(
            persona=row.handle,
            workflow_id=row.workflow_id,
            run_id=row.run_id,
            outcome=row.outcome,
            step=row.step,
            category=row.category,
            model=row.model,
            calls=row.calls,
            unsettled=row.unsettled,
            cost_usd=row.cost_usd,
        )
        for row in rows
    ]


def _table(rows: Sequence[StepCost], usd_to_eur: Decimal) -> list[str]:
    lines = [
        "| Step | Kind | Model | Calls | USD | EUR |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        note = f" ({row.unsettled} unsettled)" if row.unsettled else ""
        lines.append(
            f"| {row.step} | {row.category} | {row.model} | {row.calls}{note} "
            f"| {usd(row.cost_usd)} | {eur_exact(row.cost_usd * usd_to_eur)} |"
        )
    calls = sum(row.calls for row in rows)
    total = sum((row.cost_usd for row in rows), ZERO)
    lines.append(
        f"| **Total** | | | {calls} | {usd(total)} | {eur_exact(total * usd_to_eur)} |"
    )
    return lines


def to_markdown(
    rows: Sequence[StepCost], day: date, usd_to_eur: Decimal, *, demo: bool
) -> str:
    lines = [f"## Cost per step{' (demo data)' if demo else ''}, {day} (UTC)", ""]
    if demo:
        lines += ["Made-up costs, not what was really spent.", ""]
    if not rows:
        return "\n".join([*lines, "No paid calls that day."])
    runs = groupby(rows, key=lambda r: (r.persona, r.workflow_id, r.run_id))
    for (persona, workflow_id, run_id), group in runs:
        steps = list(group)
        outcome = next((s.outcome for s in steps if s.outcome), None)
        # In backticks: pasted into GitHub, a bare @handle would notify someone.
        who = f"`@{persona}`" if persona else "no persona"
        what = f"`{workflow_id}`" if workflow_id else "outside a workflow"
        if run_id:
            what += f" (run `{run_id[:8]}`)"
        title = f"### {who}, {what}" + (f", {outcome}" if outcome else "")
        lines += [title, "", *_table(steps, usd_to_eur), ""]
    total = sum((row.cost_usd for row in rows), ZERO)
    lines.append(
        f"Day total: {usd(total)}, {eur_exact(total * usd_to_eur)}, "
        f"{sum(row.calls for row in rows)} calls."
    )
    return "\n".join(lines)


async def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="step_costs", description=__doc__)
    parser.add_argument(
        "--day", type=date.fromisoformat, help="UTC day, YYYY-MM-DD (default: today)"
    )
    parser.add_argument("--demo", action="store_true", help="use the demo costs")
    args = parser.parse_args(argv)
    day = args.day or datetime.now(UTC).date()
    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        rows = await step_costs(create_sessions(engine), day, demo=args.demo)
    finally:
        await engine.dispose()
    print(to_markdown(rows, day, settings.usd_to_eur, demo=args.demo))


if __name__ == "__main__":
    asyncio.run(main())
