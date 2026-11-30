"""Geometry of the daily cost chart. The template draws it as inline SVG: no script."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from genai_social.admin.costs import Day

WIDTH, HEIGHT = 1040, 260
LEFT, RIGHT, TOP, BOTTOM = 56, 4, 10, 26
BAR_WIDTH = 6
LABEL_EVERY = 7
"""Days between the labels of the horizontal axis."""
TICKS = 2


@dataclass(frozen=True)
class Bar:
    day: Day
    x: float
    """Left edge of the day's whole band (the hover target)."""
    centre: float
    y: float
    height: float
    label: str | None


@dataclass(frozen=True)
class Tick:
    y: float
    label: str


@dataclass(frozen=True)
class Chart:
    width: int
    height: int
    left: int
    right: int
    top: int
    baseline: int
    band: float
    bar_width: int
    bars: Sequence[Bar]
    ticks: Sequence[Tick]


def axis_step(highest: Decimal) -> Decimal:
    """The smallest of 1, 2, 2.5 or 5 x 10^n with which TICKS steps reach `highest`."""
    if highest <= 0:
        return Decimal("0.5")
    needed = highest / TICKS
    power = Decimal(10) ** needed.adjusted()
    for factor in ("1", "2", "2.5", "5", "10"):
        if (step := Decimal(factor) * power) >= needed:
            return step
    raise AssertionError("needed < 10 x its power of ten")


def axis_labels(step: Decimal) -> list[str]:
    """Labels from 0 up, all with the same decimals: none, or at least cents."""
    exponent = step.normalize().as_tuple().exponent
    assert isinstance(exponent, int)  # it's a finite number
    decimals = max(2, -exponent) if exponent < 0 else 0
    return [f"€{step * n:,.{decimals}f}" for n in range(TICKS + 1)]


def daily_bars(days: Sequence[Day]) -> Chart:
    """One bar per day for its total. `days` must already be in euros."""
    baseline = HEIGHT - BOTTOM
    plot = baseline - TOP
    step = axis_step(max((day.total for day in days), default=Decimal(0)))
    top_value = step * TICKS
    band = (WIDTH - LEFT - RIGHT) / max(1, len(days))

    bars = []
    for index, day in enumerate(days):
        x = LEFT + index * band
        height = float(day.total / top_value) * plot
        # Counted back from the last day, so today is always labelled.
        labelled = (len(days) - 1 - index) % LABEL_EVERY == 0
        label = f"{day.day.day} {day.day:%b}" if labelled else None
        bars.append(Bar(day, x, x + band / 2, baseline - height, height, label))

    ticks = [
        Tick(baseline - plot * n / TICKS, label)
        for n, label in enumerate(axis_labels(step))
    ]
    return Chart(
        WIDTH, HEIGHT, LEFT, RIGHT, TOP, baseline, band, BAR_WIDTH, bars, ticks
    )
