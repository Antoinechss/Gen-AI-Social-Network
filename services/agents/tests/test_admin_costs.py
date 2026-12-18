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
from genai_social.admin.app import create_app, eur, eur_exact, usd
from genai_social.admin.charts import (
    LEFT,
    RIGHT,
    TOP,
    WIDTH,
    axis_labels,
    axis_step,
    daily_bars,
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
    SpawnCosts,
    SpawnLine,
    Waste,
    level,
    spending,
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
        # The main view.
        "Today €0.01 of €1.50",
        "This week €3.15 of €10.50 · derived (7 × daily cap)",
        "This month €1,120.05 of €45.00 · derived (30 × daily cap) Cap reached",
        "Everyone, today OK €0.30 of €1.50 (20.0%)",
        "Media, this week Close to cap €4.50 of €5.00 (90.0%)",
        "Highest: @nova_chef, today Cap reached €1.20 of €1.00 (120.0%)",
        "Waste 25.0% of what posts cost",
        "@nova_chef €1.80 20.0%",
        "(deleted persona) – –",
        # Details.
        "Media, this week Close to cap €4.50 €5.00 90.0%",
        "Today €0.0111 €0.00 €0.00 €0.00 €0.0111",
        "@nova_chef €5.40 3 €1.80 20.0%",
        "(deleted persona) €0.9000 0 – –",
        "Waste: €1.80",
        "rejected 2 €1.35",
        "2026-11-29 12:00 published 7 €1.12 Langfuse trace",
        "anthropic/claude-haiku-5-5 llm 12 12,345 tokens in, 678 tokens out €0.4500",
        "Details · 2 price mismatches · 1 unsettled call",
        "Unsettled calls (€0.0810)",
        "at €0.9 for $1",
    ):
        assert expected in text.replace("( €", "(€").replace(" )", ")"), expected
    assert "Demo data." not in text


def test_the_page_works_without_any_costs() -> None:
    response, _ = page(EMPTY)
    assert response.status_code == 200
    text = text_of(response.text)
    for expected in ("No costs yet.", "No runs yet.", "No calls yet.", "Waste: €0.00"):
        assert expected in text
    assert "price mismatch" not in text and "unsettled" not in text
    assert "Waste – of what posts cost" in text
    assert "nothing earlier to compare it with" in text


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
    assert f"@nova_chef Before post-old {at} video 19 €0.1260 €0.0720" in text
    assert f"@nova_chef After post-new {at} image 9 €0.0315 (-75%) €0.00" in text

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
        ("0", "0.5"),
        ("0.0002", "0.0001"),
        ("2", "1"),
        ("2.01", "2"),
        ("4.5", "2.5"),
        ("7.5", "5"),
        ("19", "10"),
    ],
)
def test_the_axis_uses_round_steps_that_fit_the_highest_bar(
    highest: str, step: str
) -> None:
    assert axis_step(Decimal(highest)) == Decimal(step)
    assert axis_step(Decimal(highest)) * 2 >= Decimal(highest)


@pytest.mark.parametrize(
    ("step", "labels"),
    [
        ("0.5", ["€0.00", "€0.50", "€1.00"]),
        ("0.0001", ["€0.0000", "€0.0001", "€0.0002"]),
        ("2.5", ["€0.00", "€2.50", "€5.00"]),
        ("500", ["€0", "€500", "€1,000"]),
    ],
)
def test_axis_labels_all_have_the_same_decimals(step: str, labels: list[str]) -> None:
    assert axis_labels(Decimal(step)) == labels


def test_each_bar_is_the_total_of_its_day() -> None:
    chart = daily_bars(days(costs(video="1", llm="3"), costs(image="2")))
    plot = chart.baseline - TOP  # 4 is the top of the axis
    assert [bar.height for bar in chart.bars[-2:]] == [plot, plot / 2]
    assert [bar.y for bar in chart.bars[-2:]] == [TOP, TOP + plot / 2]
    assert all(bar.height == 0 for bar in chart.bars[:-2])


def test_the_chart_stays_inside_its_frame_and_labels_today() -> None:
    chart = daily_bars(REPORT.trend)
    assert len(chart.bars) == 30
    assert chart.bars[0].x == LEFT
    assert chart.bars[-1].x + chart.band == pytest.approx(WIDTH - RIGHT)
    assert chart.bars[-1].label == "29 Nov"
    assert sum(bar.label is not None for bar in chart.bars) == 5


def test_the_svg_is_valid_and_the_same_numbers_are_in_a_table() -> None:
    response, _ = page()
    [svg] = re.findall(r"<svg.*?</svg>", response.text, re.DOTALL)
    root = ElementTree.fromstring(svg)
    assert len(root.findall("g")) == 30
    titles = [title.text or "" for title in root.iter("title")]
    assert titles[-2].split("\n") == [
        "2026-11-28: €1.35 (billed $1.50)",
        "llm: €0.45",
        "video: €0.90",
    ]
    assert "2026-11-28 €0.4500 €0.00 €0.00 €0.9000 €1.35" in text_of(response.text)


# --- Main view ---


@pytest.mark.parametrize(
    ("share", "expected"),
    [
        ("0", "ok"),
        ("0.8", "ok"),
        ("0.8001", "close"),
        ("0.9999", "close"),
        ("1", "reached"),
        ("1.5", "reached"),
    ],
)
def test_the_state_of_a_budget(share: str, expected: str) -> None:
    assert level(Decimal(share)) == expected


def test_weeks_and_months_are_compared_with_the_daily_cap_times_their_days() -> None:
    caps = Caps(Decimal("1.5"), Decimal(5), Decimal("0.5"))
    leap_day = datetime(2028, 2, 29, tzinfo=UTC)
    found = [
        (s.name, s.spent_eur, s.cap_eur, s.days)
        for s in spending(REPORT, caps, leap_day)
    ]
    assert found == [
        ("Today", Decimal("0.00615"), Decimal("1.5"), 1),
        ("This week", Decimal("1.75"), Decimal("10.5"), 7),
        ("This month", Decimal("622.25"), Decimal("43.5"), 29),
    ]


def test_the_third_gauge_is_the_influencer_closest_to_its_cap() -> None:
    low = Gauge("@low, today", Decimal("0.9"), Decimal(10))
    high = Gauge("@high, today", Decimal("0.2"), Decimal("0.21"))
    report = replace(REPORT, gauges=[*REPORT.gauges[:2], low, high])
    assert report.main_gauges == [*REPORT.gauges[:2], high]
    assert replace(REPORT, gauges=REPORT.gauges[:2]).main_gauges == REPORT.gauges[:2]


@pytest.mark.parametrize(
    ("before", "arrow", "words"),
    [
        ("0.2", "↑", "It was 20.0% in the 30 days before."),
        ("0.3", "↓", "It was 30.0% in the 30 days before."),
        ("0.25", "→", "It was 25.0% in the 30 days before."),
    ],
)
def test_the_waste_arrow_also_says_what_it_means(
    before: str, arrow: str, words: str
) -> None:
    response, _ = page(replace(REPORT, previous_waste_share=Decimal(before)))
    text = text_of(response.text)
    assert f"25.0% {arrow} of what posts cost" in text and words in text

    without, _ = page()
    assert not set("↑↓→") & set(without.text)


def test_only_the_essentials_are_outside_the_closed_details() -> None:
    response, _ = page()
    main, details = response.text.split('<details class="more">')
    assert "<details" not in main + details  # one section, closed by default
    assert (main.count('class="number"'), main.count('role="meter"')) == (4, 3)
    assert (main.count("<svg"), main.count("<table")) == (1, 1)
    for hidden in ("/costs.csv", "claude-haiku-5-5", "Most expensive runs"):
        assert hidden not in main and hidden in details


@pytest.mark.parametrize(
    ("amount", "shown"),
    [
        (None, "–"),
        ("0", "€0.00"),
        ("0.0099", "<€0.01"),
        ("0.01", "€0.01"),
        ("1234.567", "€1,234.57"),
    ],
)
def test_euros_are_shown_in_cents(amount: str | None, shown: str) -> None:
    assert eur(None if amount is None else Decimal(amount)) == shown


def test_details_keep_small_amounts_in_euros() -> None:
    shown = [eur_exact(Decimal(a)) for a in ("0", "0.00004", "0.0126", "1234.567")]
    assert shown == ["€0.00", "<€0.0001", "€0.0126", "€1,234.57"]


def test_amounts_are_in_euros_with_the_billed_dollars_only_in_tooltips() -> None:
    before = PipelineRun("old", NOW, "video", 19, Decimal("0.14"), Decimal("0.08"))
    comparison = Comparison("@nova_chef", before, before)
    response, _ = page(replace(REPORT, comparisons=[comparison]))
    visible = re.sub(r"<title>.*?</title>", "", response.text, flags=re.DOTALL)
    amounts = re.findall(r"\$\d+(?:[.,]\d+)*", text_of(visible))
    assert amounts == ["$1"]  # the exchange rate
    for tooltip in (
        'title="Billed in dollars: $3.50">€3.15<',  # a number
        'title="Billed in dollars: $5.00">€4.50<',  # a gauge
        'title="Billed in dollars: $2.00">€1.80<',  # an influencer
        'title="Billed in dollars: $0.1400">€0.1260<',  # in Details
        'title="Worst case in dollars, not billed yet: $0.0900">€0.0810<',
    ):
        assert tooltip in response.text, tooltip


def test_budget_amounts_are_not_changed_by_the_exchange_rate() -> None:
    gauge = Gauge("Everyone, today", Decimal("0.01"), Decimal("1.5"))
    response, _ = page(replace(REPORT, gauges=[gauge, *REPORT.gauges[1:]]))
    assert "€0.01 of €1.50 (0.7%)" in text_of(response.text)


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
    assert ",10,,,,,,,,0.0000001000,,,,false," in row  # the 2 cache units: ADR 0059


def test_the_spawn_pool_is_shown_apart_and_only_when_there_is_one() -> None:
    from dataclasses import replace
    from uuid import UUID

    pool = SpawnCosts(
        today=Decimal("3.5"),
        week=Decimal(7),
        month=Decimal(9),
        gauge=Gauge("Spawns, today", Decimal("3.15"), Decimal(27)),
        spawns=(
            SpawnLine(
                UUID("2a4c6e80-1b3d-4f5a-9c7e-8d0f1a3b5c7e"),
                4,
                Decimal("3.5"),
                NOW,
            ),
        ),
        unsettled=1,
    )
    response, _ = page(replace(REPORT, spawn=pool))
    text = text_of(response.text)
    assert "Spawns" in text and "2a4c6e80-1b3d-4f5a-9c7e-8d0f1a3b5c7e" in text
    assert "Spawns, today" in text and "1 unsettled call" in text
    assert "apart from the agents" in text
    assert "Spawns, today" not in text_of(page(REPORT)[0].text)
