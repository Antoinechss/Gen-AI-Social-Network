"""Print a short cost report from the ledger, as Markdown.

    uv run python -m genai_social.admin.cost_report [--demo]

Read-only, and free: it's what the Costs page shows, in euros. Used by /cost-check, and
by the nightly workflow (on demo data: the real ledger isn't reachable from GitHub).
"""

import argparse
import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime

from genai_social.admin.app import eur, eur_exact, percent, utc
from genai_social.admin.costs import (
    DAYS,
    Caps,
    CostReport,
    PostgresCostStore,
    spending,
)
from genai_social.db.engine import create_engine, create_sessions
from genai_social.settings import get_settings

LEVELS = {"ok": "OK", "close": "close to cap", "reached": "CAP REACHED"}
TOP_RUNS = 3


def to_markdown(report: CostReport, caps: Caps, now: datetime, *, demo: bool) -> str:
    lines = [f"## Cost report{' (demo data)' if demo else ''}, {utc(now)} UTC", ""]
    if demo:
        lines += ["Made-up costs, not what was really spent.", ""]
    lines += ["| Budget | Spent | Cap | State |", "|---|---|---|---|"]
    for gauge in (*spending(report, caps, now), *report.gauges):
        derived = " (derived)" if getattr(gauge, "days", 1) > 1 else ""
        lines.append(
            f"| {gauge.name} | {eur(gauge.spent_eur)} | {eur(gauge.cap_eur)}{derived} "
            f"| {LEVELS[gauge.level]} |"
        )
    rate = caps.usd_to_eur
    lines += [
        "",
        (
            f"- Waste, last {DAYS} days: {percent(report.waste_share)} of what posts cost "
            f"({percent(report.previous_waste_share)} in the {DAYS} days before)"
        ),
        (
            f"- Unsettled calls: {report.unsettled} "
            f"({eur_exact(report.unsettled_cost * rate)} at worst)"
        ),
        f"- Price mismatches: {report.mismatches}",
    ]
    if report.runs:
        lines += ["", f"Most expensive runs, last {DAYS} days:"]
    lines += [
        f"- `{run.workflow_id}`: {eur_exact(run.total * rate)}, {run.calls} calls, "
        f"{run.outcome or 'no outcome'}"
        for run in report.runs[:TOP_RUNS]
    ]
    return "\n".join(lines)


async def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cost_report", description=__doc__)
    parser.add_argument("--demo", action="store_true", help="use the demo costs")
    demo = parser.parse_args(argv).demo
    settings = get_settings()
    caps = Caps(
        daily_eur=settings.daily_budget_eur,
        weekly_media_eur=settings.weekly_media_budget_eur,
        usd_to_eur=settings.usd_to_eur,
        persona_daily_eur=settings.persona_daily_budget_eur,
        spawn_daily_usd=settings.spawn_daily_usd,
        spawned_monthly_eur=settings.spawned_monthly_eur,
    )
    now = datetime.now(UTC)
    engine = create_engine(settings.database_url)
    try:
        store = PostgresCostStore(create_sessions(engine), caps)
        report = await store.report(now, demo=demo)
    finally:
        await engine.dispose()
    print(to_markdown(report, caps, now, demo=demo))


if __name__ == "__main__":
    asyncio.run(main())
