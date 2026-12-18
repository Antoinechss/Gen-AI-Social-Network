"""What a saved run writes next to its run.json: the page, and the scorecard compared
with the previous run of the same seed."""

from pathlib import Path

from tests.simulation.bench.page import render_page
from tests.simulation.bench.record import RunRecord
from tests.simulation.bench.score import lines, previous


def write_outputs(record: RunRecord, folder: Path, runs: Path) -> list[str]:
    """Write page.html; returns the scorecard's lines for the terminal."""
    before = previous(record, runs)
    (folder / "page.html").write_text(render_page(record, before))
    head = (
        f"Scorecard (compared with {before.started_at:%Y-%m-%d %H:%M}):"
        if before
        else "Scorecard (no earlier run of the same seed):"
    )
    return [head, *lines(record, before)]
