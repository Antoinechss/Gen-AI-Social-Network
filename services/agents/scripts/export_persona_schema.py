"""Write the Persona JSON Schema to schemas/persona.schema.json.

Usage: uv run python scripts/export_persona_schema.py
"""

import json
from pathlib import Path

from genai_social.agents.schemas.persona import Persona

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "persona.schema.json"


def render_persona_schema() -> str:
    return json.dumps(Persona.model_json_schema(), indent=2) + "\n"


def main() -> None:
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(render_persona_schema())
    print(f"Wrote {SCHEMA_PATH}")


if __name__ == "__main__":
    main()
