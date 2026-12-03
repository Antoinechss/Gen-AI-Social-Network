"""The Markdown cost per step."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from genai_social.admin.step_costs import StepCost, to_markdown

DAY = date(2026, 12, 2)
PLAN = StepCost(
    persona="nova_chef",
    workflow_id="post-nova_chef-1",
    run_id="run-1",
    outcome="published",
    step="Plan",
    category="llm",
    model="m",
    calls=2,
    unsettled=0,
    cost_usd=Decimal("0.1"),
)


def test_each_run_has_its_steps_and_total_and_the_day_has_one() -> None:
    rows = [
        PLAN,
        replace(
            PLAN,
            step="Generate",
            category="video",
            calls=1,
            unsettled=1,
            cost_usd=Decimal(2),
        ),
        replace(
            PLAN,
            persona=None,
            workflow_id=None,
            run_id=None,
            outcome=None,
            step="Moderate",
            calls=1,
            cost_usd=Decimal("0.0001"),
        ),
    ]
    text = to_markdown(rows, DAY, Decimal("0.5"), demo=False)
    for expected in (
        "## Cost per step, 2026-12-02 (UTC)",
        "### `@nova_chef`, `post-nova_chef-1` (run `run-1`), published",
        "| Plan | llm | m | 2 | $0.1000 | €0.0500 |",
        "| Generate | video | m | 1 (1 unsettled) | $2.00 | €1.00 |",
        "| **Total** | | | 3 | $2.10 | €1.05 |",
        "### no persona, outside a workflow",
        "Day total: $2.10, €1.05, 4 calls.",
    ):
        assert expected in text, expected


def test_a_day_without_calls_says_so() -> None:
    text = to_markdown([], DAY, Decimal(1), demo=True)
    assert "No paid calls that day." in text and "(demo data)" in text
