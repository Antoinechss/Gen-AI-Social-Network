"""The Costs page over a fake store: access, rendering, links, chart and export."""

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.__main__ import langfuse_project_url
from genai_social.admin.app import create_app, usd
from genai_social.admin.charts import (
    LEFT,
    RIGHT,
    TOP,
    WIDTH,
    axis_labels,
    axis_step,
    stacked_bars,
)
from genai_social.admin.costs import (
    CSV_COLUMNS,
    Caps,
    Comparison,
    CostReport,
    Day,
    Gauge,
    ModelCosts,
    PersonaCosts,
    PipelineRun,
    RunCosts,
    Waste,
    to_csv,
)
from genai_social.db.agent_tables import CostEventRow
from genai_social.llm.budget import CATEGORIES
from genai_social.settings import Settings
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
TRACE = "0" * 31 + "1"
PROJECT = "https://cloud.langfuse.com/project/p1"


def costs(**amounts: str) -> dict[str, Decimal]:
    return {name: Decimal(amounts.get(name, "0")) for name in CATEGORIES}


def days(*costs_by_day: dict[str, Decimal]) -> list[Day]:
    first = date(2026, 10, 31)
    padding = [costs()] * (30 - len(costs_by_day))
    return [
        Day(first + timedelta(days=n), by_category)
        for n, by_category in enumerate([*padding, *costs_by_day])
    ]


REPORT = CostReport(
    totals={
        "today": costs(llm="0.0123"),
        "week": costs(llm="1", video="2.5"),
        "month": costs(llm="10", image="1234.5"),
    },
    gauges=[
        Gauge("Everyone, today", Decimal("0.3"), Decimal("1.5")),
        Gauge("Media, this week", Decimal("4.5"), Decimal(5)),
        Gauge("@nova_chef, today", Decimal("1.2"), Decimal(1)),
    ],
    trend=days(costs(llm="0.5", video="1"), costs(llm="0.0123")),
    personas=[
        PersonaCosts("@nova_chef", Decimal(6), 3, Decimal("0.2")),
        PersonaCosts("(deleted persona)", Decimal(1), 0, None),
    ],
    waste=[
        Waste("rejected", Decimal("1.5"), 2),
        Waste("dropped", Decimal("0.5"), 1),
        Waste("failed", Decimal(0), 0),
    ],
    post_costs=Decimal(8),
    runs=[
        RunCosts(
            "post-<b>1</b>",
            "run-1",
            "@nova_chef",
            NOW,
            7,
            Decimal("1.25"),
            "published",
            TRACE,
        )
    ],
    models=[
        ModelCosts(
            "anthropic",
            "claude-haiku-5-5",
            "llm",
            12,
            Decimal("0.5"),
            {"tokens_in": Decimal(12345), "tokens_out": Decimal(678)},
            2,
        )
    ],
    unsettled=1,
    unsettled_cost=Decimal("0.09"),
    mismatches=2,
)
EMPTY = CostReport(
    totals={name: costs() for name in ("today", "week", "month")},
    gauges=[],
    trend=days(),
    personas=[],
    waste=[],
    post_costs=Decimal(0),
    runs=[],
    models=[],
    unsettled=0,
    unsettled_cost=Decimal(0),
)


class FakeCostStore:
    def __init__(self, report: CostReport) -> None:
        self.result = report
        self.asked: list[tuple[str, datetime, bool]] = []

    async def report(self, now: datetime, *, demo: bool) -> CostReport:
        self.asked.append(("report", now, demo))
        return self.result

    async def export(self, now: datetime, *, demo: bool) -> str:
        self.asked.append(("export", now, demo))
        return "id,ts\r\n"


def page(
    report: CostReport = REPORT,
    path: str = "/costs",
    project_url: str | None = PROJECT,
    logged_in: bool = True,
) -> tuple[Any, FakeCostStore]:
    store = FakeCostStore(report)
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=store,
        caps=Caps(Decimal("1.5"), Decimal(5), Decimal("0.9")),
        langfuse_project_url=project_url,
        clock=lambda: NOW,
    )
    http = TestClient(app, follow_redirects=False)
    headers = {"Authorization": f"Bearer {TOKEN}"} if logged_in else {}
    return http.get(path, headers=headers), store


def text_of(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


# --- Page ---


@pytest.mark.parametrize("path", ["/costs", "/costs.csv", "/costs?demo=1"])
def test_costs_need_the_admin_token(path: str) -> None:
    response, store = page(path=path, logged_in=False)
    assert (response.status_code, response.headers["location"]) == (303, "/login")
    assert store.asked == []


def test_the_page_shows_every_section() -> None:
    response, store = page()
    assert response.status_code == 200
    assert store.asked == [("report", NOW, False)]
    text = text_of(response.text)
    for expected in (
        "Today $0.0123",
        "This week $3.50",
        "This month $1,244.50",
        "€0.3000 of €1.50 (20.0%)",
        "€4.5000 of €5.00 (90.0%) ⚠ close to the cap",
        "€1.2000 of €1.00 (120.0%) ⛔ cap reached",
        "@nova_chef $6.00 3 $2.00 20.0%",
        "(deleted persona) $1.00 0 – –",
        "Waste: $2.00 (25.0% of what posts cost)",
        "rejected 2 $1.50",
        "2026-11-29 12:00 published 7 $1.25 Langfuse trace",
        "anthropic/claude-haiku-5-5 llm 12 12,345 tokens in, 678 tokens out $0.5000",
        "2 price mismatches.",
        "1 unsettled call ( $0.0900 )",
        "at €0.9 for $1",
    ):
        assert expected in text.replace("($0.0900)", "( $0.0900 )"), expected
    assert "Demo data." not in text


def test_the_page_works_without_any_costs() -> None:
    response, _ = page(EMPTY)
    assert response.status_code == 200
    text = text_of(response.text)
    for expected in ("No costs yet.", "No runs yet.", "No calls yet.", "Waste: $0.00"):
        assert expected in text
    assert "mismatch" not in text.replace("Price mismatches", "")
    assert "unsettled" not in text


def test_demo_data_is_only_shown_when_asked_for_and_is_labelled() -> None:
    response, store = page(path="/costs?demo=1")
    assert store.asked == [("report", NOW, True)]
    assert "Demo data." in response.text
    assert 'href="/costs.csv?demo=1"' in response.text


def test_the_page_needs_no_script_and_escapes_names() -> None:
    response, _ = page()
    assert response.text.count("<script") == 1  # the pinned HTMX, as on every page
    assert "post-&lt;b&gt;1&lt;/b&gt;" in response.text
    assert (
        "unsafe-inline"
        not in (response.headers["content-security-policy"].split("style-src")[0])
    )


def test_the_page_compares_a_post_before_and_after() -> None:
    before = PipelineRun("post-old", NOW, "video", 19, Decimal("0.14"), Decimal("0.08"))
    after = PipelineRun("post-new", NOW, "image", 9, Decimal("0.035"), Decimal(0))
    comparison = Comparison("@nova_chef", before, after)
    response, _ = page(replace(REPORT, comparisons=[comparison]))
    text = text_of(response.text)
    at = "2026-11-29 12:00"
    assert f"@nova_chef Before post-old {at} video 19 $0.1400 $0.0800" in text
    assert f"@nova_chef After post-new {at} image 9 $0.0350 (-75%) $0.00" in text

    without, _ = page()
    assert "before and after" not in without.text


# --- Langfuse links ---


def test_runs_link_to_their_costliest_trace() -> None:
    response, _ = page()
    assert f'href="{PROJECT}/traces/{TRACE}"' in response.text
    assert "LANGFUSE_PROJECT_ID" not in response.text


def test_without_a_project_the_trace_id_is_shown_instead() -> None:
    response, _ = page(project_url=None)
    assert f"<code>{TRACE}</code>" in response.text
    assert "/traces/" not in response.text
    assert "LANGFUSE_PROJECT_ID" in response.text


def test_untraced_runs_have_no_link() -> None:
    run = replace(REPORT.runs[0], trace_id=None)
    response, _ = page(replace(REPORT, runs=[run]))
    assert "Langfuse trace" not in response.text


@pytest.mark.parametrize(
    ("host", "project", "expected"),
    [
        ("https://cloud.langfuse.com/", "p1", PROJECT),
        ("https://lf.test", "a/b", "https://lf.test/project/a%2Fb"),
        ("https://cloud.langfuse.com", None, None),
        ("javascript:alert(1)//", "p1", None),
    ],
)
def test_the_project_url_comes_from_the_settings(
    host: str, project: str | None, expected: str | None
) -> None:
    settings = Settings(langfuse_host=host, langfuse_project_id=project)
    assert langfuse_project_url(settings) == expected


# --- Formatting ---


@pytest.mark.parametrize(
    ("amount", "shown"),
    [
        (None, "–"),
        ("0", "$0.00"),
        ("0.00004", "<$0.0001"),
        ("0.0001", "$0.0001"),
        ("0.5", "$0.5000"),
        ("1", "$1.00"),
        ("1234.567", "$1,234.57"),
    ],
)
def test_small_costs_stay_readable(amount: str | None, shown: str) -> None:
    assert usd(None if amount is None else Decimal(amount)) == shown


# --- Chart ---


@pytest.mark.parametrize(
    ("highest", "step"),
    [
        ("0", "0.25"),
        ("0.0003", "0.0001"),
        ("4", "1"),
        ("4.01", "2"),
        ("9", "2.5"),
        ("15", "5"),
        ("39", "10"),
    ],
)
def test_the_axis_uses_round_steps_that_fit_the_highest_bar(
    highest: str, step: str
) -> None:
    assert axis_step(Decimal(highest)) == Decimal(step)
    assert axis_step(Decimal(highest)) * 4 >= Decimal(highest)


@pytest.mark.parametrize(
    ("step", "labels"),
    [
        ("0.5", ["$0.00", "$0.50", "$1.00", "$1.50", "$2.00"]),
        ("0.0001", ["$0.0000", "$0.0001", "$0.0002", "$0.0003", "$0.0004"]),
        ("2.5", ["$0.00", "$2.50", "$5.00", "$7.50", "$10.00"]),
        ("500", ["$0", "$500", "$1,000", "$1,500", "$2,000"]),
    ],
)
def test_axis_labels_all_have_the_same_decimals(step: str, labels: list[str]) -> None:
    assert axis_labels(Decimal(step)) == labels


def test_bars_stack_categories_in_a_fixed_order_at_their_exact_height() -> None:
    chart = stacked_bars(days(costs(video="1", llm="3"), costs(image="2")))
    stacked, single = chart.bars[-2:]
    assert [s.category for s in stacked.segments] == ["llm", "video"]
    assert [s.category for s in single.segments] == ["image"]
    assert all(bar.segments == [] for bar in chart.bars[:-2])

    plot = chart.baseline - TOP  # $4 is the top of the axis
    tops = [min(heights(bar.segments[-1].path)) for bar in (stacked, single)]
    assert tops == pytest.approx([TOP, TOP + plot / 2], abs=0.1)
    first, second = (heights(segment.path) for segment in stacked.segments)
    assert max(first) == chart.baseline
    assert min(first) - max(second) == pytest.approx(2, abs=0.11)  # the gap


def heights(path: str) -> list[float]:
    """The y coordinates in a segment's path."""
    values = re.findall(r"V([\d.]+)|[MQ ][\d.]+,([\d.]+)", path)
    return [float(vertical or point) for vertical, point in values]


def test_the_chart_stays_inside_its_frame_and_labels_today() -> None:
    chart = stacked_bars(REPORT.trend)
    assert len(chart.bars) == 30
    assert chart.bars[0].x == LEFT
    assert chart.bars[-1].x + chart.band == pytest.approx(WIDTH - RIGHT)
    assert chart.bars[-1].label == "29 Nov"
    assert sum(bar.label is not None for bar in chart.bars) == 6


def test_the_svg_is_valid_and_the_same_numbers_are_in_a_table() -> None:
    response, _ = page()
    [svg] = re.findall(r"<svg.*?</svg>", response.text, re.DOTALL)
    root = ElementTree.fromstring(svg)
    assert len(root.findall("g")) == 30
    titles = [title.text or "" for title in root.iter("title")]
    assert titles[-2].split("\n") == [
        "2026-11-28: $1.50",
        "llm: $0.5000",
        "video: $1.00",
    ]
    assert "2026-11-28 $0.5000 $0.00 $0.00 $1.00 $1.50" in text_of(response.text)
    for category in CATEGORIES:  # colour is never the only clue
        assert f"fill-{category}" in response.text


# --- Export ---


@pytest.mark.parametrize(
    ("path", "demo", "name"),
    [
        ("/costs.csv", False, "costs-2026-11-29.csv"),
        ("/costs.csv?demo=1", True, "costs-demo-2026-11-29.csv"),
    ],
)
def test_the_export_is_a_csv_download(path: str, demo: bool, name: str) -> None:
    response, store = page(path=path)
    assert store.asked == [("export", NOW, demo)]
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == f'attachment; filename="{name}"'
    assert response.text == "id,ts\r\n"


def test_csv_cells_are_plain_and_cannot_be_formulas() -> None:
    event = CostEventRow(
        id=uuid4(),
        ts=NOW,
        category="llm",
        provider="anthropic",
        model='=HYPERLINK("x")',
        step="+1, or 2",
        units={"tokens_in": 10},
        cost_usd=Decimal("0.0000001000"),
        mismatch=False,
        demo=False,
    )
    header, row = to_csv([(event, "@nova")]).splitlines()
    assert header == ",".join(CSV_COLUMNS)
    assert row.startswith(f"{event.id},2026-11-29T12:00:00+00:00,llm,anthropic,")
    assert '"\'=HYPERLINK(""x"")"' in row
    assert '"\'+1, or 2"' in row
    assert "'@nova" in row
    assert ",10,,,,0.0000001000,,,,false," in row
