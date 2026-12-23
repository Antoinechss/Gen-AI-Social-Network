"""Genials never see their popularity score: only the admin reads it here (ADR 0073)."""

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "genai_social"
ALLOWED = {SRC / "db" / "api_tables.py", SRC / "admin" / "agents.py"}


def test_only_the_admin_reads_the_scores() -> None:
    readers = {
        path
        for path in SRC.rglob("*.py")
        if "genial_scores" in (text := path.read_text()) or "GenialScoreRow" in text
    }
    assert readers <= ALLOWED, sorted(
        str(p.relative_to(SRC)) for p in readers - ALLOWED
    )
