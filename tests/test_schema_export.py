import json
from pathlib import Path

from genai_social.agents.schemas.persona import Persona

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "schemas" / "persona.schema.json"


def test_exported_schema_is_up_to_date() -> None:
    assert SCHEMA_FILE.exists(), "run: uv run python scripts/export_persona_schema.py"
    assert json.loads(SCHEMA_FILE.read_text()) == Persona.model_json_schema(), (
        "schema is stale; run: uv run python scripts/export_persona_schema.py"
    )
