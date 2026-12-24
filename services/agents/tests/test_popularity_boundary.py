"""Genials never see their popularity: only the admin reads the scores here, and nothing
here reads the owners' popularity news (ADR 0073, ADR 0079)."""

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "genai_social"
TABLES = SRC / "db" / "api_tables.py"


def readers(*names: str) -> set[Path]:
    return {
        path
        for path in SRC.rglob("*.py")
        if any(name in path.read_text() for name in names)
    }


def test_only_the_admin_reads_the_scores() -> None:
    found = readers("genial_scores", "GenialScoreRow")
    allowed = {TABLES, SRC / "admin" / "agents.py"}
    assert found <= allowed, sorted(str(p.relative_to(SRC)) for p in found - allowed)


def test_nothing_reads_the_popularity_news() -> None:
    found = readers("popularity_events", "PopularityEventRow")
    assert found <= {TABLES}, sorted(str(p.relative_to(SRC)) for p in found - {TABLES})
