"""The Markdown cost report."""

from dataclasses import replace
from decimal import Decimal

from genai_social.admin.cost_report import to_markdown
from genai_social.admin.costs import Caps
from tests.test_admin_costs import EMPTY, NOW, REPORT

CAPS = Caps(Decimal("1.5"), Decimal(5), Decimal("0.9"))


def test_the_report_shows_budgets_waste_and_problems_in_euros() -> None:
    report = replace(REPORT, previous_waste_share=Decimal("0.2"))
    text = to_markdown(report, CAPS, NOW, demo=False)
    for expected in (
        "## Cost report, 2026-11-29 12:00 UTC",
        "| Today | €0.01 | €1.50 | OK |",
        "| This week | €3.15 | €10.50 (derived) | OK |",
        "| Media, this week | €4.50 | €5.00 | close to cap |",
        "| @nova_chef, today | €1.20 | €1.00 | CAP REACHED |",
        "25.0% of what posts cost (20.0% in the 30 days before)",
        "Unsettled calls: 1 (€0.0810 at worst)",
        "Price mismatches: 2",
        "7 calls, published",
    ):
        assert expected in text, expected
    assert "demo" not in text and "$" not in text


def test_demo_reports_say_so_and_empty_ones_work() -> None:
    text = to_markdown(EMPTY, CAPS, NOW, demo=True)
    assert "(demo data)" in text and "not what was really spent" in text
    assert "Most expensive runs" not in text
