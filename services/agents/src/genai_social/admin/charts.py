"""Geometry of the daily cost chart. The template draws it as inline SVG: no script."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from genai_social.admin.costs import Day
from genai_social.llm.budget import CATEGORIES

WIDTH, HEIGHT = 940, 260
LEFT, RIGHT, TOP, BOTTOM = 64, 8, 12, 28
BAR_WIDTH = 18
GAP = 2
"""Between the segments of a bar, so neighbours stay distinct without borders."""
RADIUS = 4
LABEL_EVERY = 5
"""Days between the labels of the horizontal axis."""
TICKS = 4


@dataclass(frozen=True)
class Segment:
    category: str
    path: str


@dataclass(frozen=True)
class Bar:
    day: Day
    x: float
    """Left edge of the day's whole band (the hover target)."""
    centre: float
    segments: Sequence[Segment]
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
    bars: Sequence[Bar]
    ticks: Sequence[Tick]


def axis_step(highest: Decimal) -> Decimal:
    """The smallest of 1, 2, 2.5 or 5 x 10^n with which TICKS steps reach `highest`."""
    if highest <= 0:
        return Decimal("0.25")
    needed = highest / TICKS
    power = Decimal(10) ** needed.adjusted()
    for factor in ("1", "2", "2.5", "5", "10"):
        if (step := Decimal(factor) * power) >= needed:
            return step
    raise AssertionError("needed < 10 x its power of ten")


def _rectangle(x: float, y: float, height: float, rounded: bool) -> str:
    """A segment as a path: only the top of a bar is rounded."""
    r = min(RADIUS, height) if rounded else 0
    right, bottom = x + BAR_WIDTH, y + height
    return (
        f"M{x:.1f},{bottom:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}"
        f"H{right - r:.1f}Q{right:.1f},{y:.1f} {right:.1f},{y + r:.1f}V{bottom:.1f}Z"
    )


def axis_labels(step: Decimal) -> list[str]:
    """Labels from 0 up, all with the same decimals: none, or at least cents."""
    exponent = step.normalize().as_tuple().exponent
    assert isinstance(exponent, int)  # it's a finite number
    decimals = max(2, -exponent) if exponent < 0 else 0
    return [f"${step * n:,.{decimals}f}" for n in range(TICKS + 1)]


def stacked_bars(days: Sequence[Day]) -> Chart:
    baseline = HEIGHT - BOTTOM
    plot = baseline - TOP
    step = axis_step(max((day.total for day in days), default=Decimal(0)))
    top_value = step * TICKS
    band = (WIDTH - LEFT - RIGHT) / max(1, len(days))

    bars = []
    for index, day in enumerate(days):
        x = LEFT + index * band
        centre = x + band / 2
        shown = [c for c in CATEGORIES if day.costs.get(c)]
        segments, y = [], float(baseline)
        for category in shown:
            height = float(day.costs[category] / top_value) * plot
            y -= height
            is_top = category == shown[-1]
            # The gap is taken from the segment, so totals keep their exact height.
            visible = height if is_top else max(height - GAP, 0.5)
            path = _rectangle(
                centre - BAR_WIDTH / 2, y + height - visible, visible, is_top
            )
            segments.append(Segment(category, path))
        # Counted back from the last day, so today is always labelled.
        labelled = (len(days) - 1 - index) % LABEL_EVERY == 0
        label = f"{day.day.day} {day.day:%b}" if labelled else None
        bars.append(Bar(day, x, centre, segments, label))

    ticks = [
        Tick(baseline - plot * n / TICKS, label)
        for n, label in enumerate(axis_labels(step))
    ]
    return Chart(WIDTH, HEIGHT, LEFT, RIGHT, TOP, baseline, band, bars, ticks)
